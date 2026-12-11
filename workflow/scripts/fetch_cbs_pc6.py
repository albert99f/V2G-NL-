import time
import zipfile
from pathlib import Path
import pandas as pd
import requests

url = snakemake.params.url
pc6_year = int(snakemake.params.year)
raw_zip = Path(snakemake.output.raw_zip).resolve()
out_parquet = Path(snakemake.output.parquet).resolve()
raw_zip.parent.mkdir(parents=True, exist_ok=True)
out_parquet.parent.mkdir(parents=True, exist_ok=True)

sess = requests.Session()
sess.headers.update({"User-Agent": "Mozilla/5.0 (TUDelft-V2G-NL-Pipeline)"})

print(f"[CBS PC6 {pc6_year}] Downloading {url} ...")
for attempt in range(4):
    try:
        with sess.get(url, stream=True, timeout=180) as r:
            r.raise_for_status()
            tmp = raw_zip.with_suffix(".zip.part")
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
            tmp.replace(raw_zip)
        break
    except Exception:
        if attempt == 3:
            raise
        time.sleep(2 ** attempt)

print(f"[CBS PC6 {pc6_year}] Saved {raw_zip.name} ({raw_zip.stat().st_size / 1e6:.2f} MB)")

with zipfile.ZipFile(raw_zip, "r") as zf:
    members = [m for m in zf.namelist() if m.lower().endswith(".csv") and "pc6" in m.lower()]
    if not members:
        members = [m for m in zf.namelist() if m.lower().endswith(".csv")]
    if not members:
        raise FileNotFoundError(f"No CSV found in {raw_zip}: {zf.namelist()}")
    # Pick the largest CSV (the full PC6-huisnummer-buurt-wijk-gemeente lookup table)
    target = max(members, key=lambda m: zf.getinfo(m).file_size)
    print(f"[CBS PC6 {pc6_year}] Parsing {target} ...")
    with zf.open(target) as f:
        header_line = f.readline().decode("utf-8-sig", errors="replace").strip()
    sep = ";" if header_line.count(";") >= header_line.count(",") else ","
    cols = [c.strip().strip('"') for c in header_line.split(sep)]
    pc6_col = next(c for c in cols if "pc6" in c.lower())
    wijk_col = next(c for c in cols if "wijk" in c.lower())
    gm_col = next((c for c in cols if "gem" in c.lower()), None)

    usecols = [pc6_col, wijk_col] + ([gm_col] if gm_col else [])
    with zf.open(target) as f:
        df = pd.read_csv(f, sep=sep, usecols=usecols, dtype=str, encoding="utf-8-sig")

df["pc6"] = df[pc6_col].astype(str).str.strip().str.upper().str.replace(" ", "", regex=False)
wijk_raw = df[wijk_col].astype(str).str.strip()
# CBS pc6huisnr wijk codes can be numeric (e.g. 1400 or 001400) or alphanumeric (e.g. 0363AA or WK0363AA)
wijk_clean = wijk_raw.str.upper().str.replace("^WK", "", regex=True)
wijk_clean = wijk_clean.where(wijk_clean.str.len() >= 6, wijk_clean.str.zfill(6))
df["district_code"] = "WK" + wijk_clean

# Majority wijk per PC6 (handles rare PC6s straddling two districts, weighted by address count)
counts = df.groupby(["pc6", "district_code"], as_index=False).size()
counts = counts.sort_values(["pc6", "size", "district_code"], ascending=[True, False, True])
pc6_tot = counts.groupby("pc6")["size"].sum().rename("n_addresses")
pc6_map = counts.drop_duplicates(subset=["pc6"], keep="first").merge(pc6_tot, on="pc6")
pc6_map["share_primary_wijk"] = pc6_map["size"] / pc6_map["n_addresses"]
pc6_map = pc6_map[["pc6", "district_code", "n_addresses", "share_primary_wijk"]].sort_values("pc6").reset_index(drop=True)

pc6_map.to_parquet(out_parquet, index=False)
print(
    f"[CBS PC6 {pc6_year}] Saved {len(pc6_map):,} unique PC6 -> {pc6_map['district_code'].nunique():,} districts "
    f"(split-wijk PC6s: {(pc6_map['share_primary_wijk'] < 1.0).sum():,}) -> {out_parquet}"
)

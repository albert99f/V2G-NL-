from concurrent.futures import ThreadPoolExecutor, as_completed
import io
from pathlib import Path
import re
import time
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
import zipfile

import numpy as np
import pandas as pd
import requests


def encode_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, quote(parts.path, safe="/%()"), parts.query, parts.fragment))


def parse_num(val) -> float:
    if val is None:
        return np.nan
    s = str(val).strip()
    if s in ("", "-", "nan", "NaN", "None"):
        return np.nan
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return np.nan


def download_zip(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 500:
        try:
            with zipfile.ZipFile(dest, "r"):
                return dest
        except zipfile.BadZipFile:
            dest.unlink(missing_ok=True)
    req_url = encode_url(url)
    last_err = None
    headers = {"User-Agent": "Mozilla/5.0 (compatible; V2G-NL-research-pipeline/1.0)"}
    for attempt in range(5):
        try:
            time.sleep(0.12)
            r = requests.get(req_url, headers=headers, timeout=45)
            if r.status_code in (403, 429, 502, 503, 504):
                raise requests.HTTPError(f"{r.status_code} {r.reason}", response=r)
            r.raise_for_status()
            dest.write_bytes(r.content)
            with zipfile.ZipFile(dest, "r"):
                return dest
        except Exception as exc:
            last_err = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed downloading {url}: {last_err}")


def parse_strategy_zip(zip_path: Path) -> list[dict]:
    records = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        strat_names = [n for n in zf.namelist() if n.lower().endswith("_strategie.csv")]
        if not strat_names:
            return records
        raw_txt = zf.read(strat_names[0]).decode("utf-8-sig", errors="replace").splitlines()
    if not raw_txt:
        return records

    hdr = [h.strip() for h in raw_txt[0].split(";")]
    col_idx = {h: i for i, h in enumerate(hdr)}
    strat_col = "Laagste_Nationale_Kosten" if "Laagste_Nationale_Kosten" in col_idx else (
        "LN_0BCM_combined.csv" if "LN_0BCM_combined.csv" in col_idx else None
    )
    if strat_col is None or "Code_Indicator" not in col_idx:
        return records
    i_lnk = col_idx[strat_col]
    i_0bcm = col_idx.get("LN_0BCM_combined.csv")
    i_ref23 = col_idx.get("Referentie_2023")
    i_ind = col_idx["Code_Indicator"]
    i_buurt = col_idx.get("I01_buurtcode", 0)
    i_wijk = col_idx.get("I03_wijkcode", 2)
    i_gm = col_idx.get("I05_gemeentecode", 4)
    i_dw = col_idx.get("I09_aantal_woningen [Aansluiting]", 8)
    i_ut = col_idx.get("I10_aantal_utiliteit [Aansluiting]", 9)
    i_weq = col_idx.get("I11_woningequivalenten [Woning]", 10)
    i_excl = col_idx.get("I13_Uitgesloten", 12)

    want_ind = {
        "V01_Strategievariant",
        "A01_Aansl_aardgas",
        "A02_Aansl_eWP",
        "A03_Aansl_MT",
        "A04_Aansl_LT",
        "A05_Aansl_hWP_HG",
        "A06_Aansl_HR_HG",
        "H37_Input_elektriciteit_w",
    }

    by_buurt = {}
    for ln in raw_txt[1:]:
        if not ln.strip():
            continue
        p = ln.split(";")
        if len(p) <= max(i_lnk, i_ind):
            continue
        ind = p[i_ind].strip()
        if ind not in want_ind:
            continue
        bu = p[i_buurt].strip()
        if bu not in by_buurt:
            wk = p[i_wijk].strip()
            if wk.isdigit():
                wk = "WK" + wk
            gm = p[i_gm].strip()
            if gm.isdigit():
                gm = "GM" + gm
            by_buurt[bu] = {
                "buurt_code": bu,
                "district_code": wk,
                "municipality_code": gm,
                "dwellings": parse_num(p[i_dw]),
                "util": parse_num(p[i_ut]),
                "weq": parse_num(p[i_weq]),
                "excluded": p[i_excl].strip().lower() == "true",
                "v01": "",
                "a01_gas": 0.0,
                "a02_ewp": 0.0,
                "a03_mt": 0.0,
                "a04_lt": 0.0,
                "a05_hwp": 0.0,
                "a06_hr": 0.0,
                "a01_gas_0bcm": 0.0,
                "a02_ewp_0bcm": 0.0,
                "a03_mt_0bcm": 0.0,
                "a04_lt_0bcm": 0.0,
                "a05_hwp_0bcm": 0.0,
                "a06_hr_0bcm": 0.0,
                "h37_lnk": np.nan,
                "h37_ref23": np.nan,
            }
        rec = by_buurt[bu]
        val_str = p[i_lnk].strip()
        val_0bcm = p[i_0bcm].strip() if (i_0bcm is not None and i_0bcm < len(p)) else val_str
        if ind == "V01_Strategievariant":
            rec["v01"] = val_str.lower()
        elif ind == "A01_Aansl_aardgas":
            v = parse_num(val_str)
            rec["a01_gas"] = 0.0 if np.isnan(v) else v
            v0 = parse_num(val_0bcm)
            rec["a01_gas_0bcm"] = 0.0 if np.isnan(v0) else v0
        elif ind == "A02_Aansl_eWP":
            v = parse_num(val_str)
            rec["a02_ewp"] = 0.0 if np.isnan(v) else v
            v0 = parse_num(val_0bcm)
            rec["a02_ewp_0bcm"] = 0.0 if np.isnan(v0) else v0
        elif ind == "A03_Aansl_MT":
            v = parse_num(val_str)
            rec["a03_mt"] = 0.0 if np.isnan(v) else v
            v0 = parse_num(val_0bcm)
            rec["a03_mt_0bcm"] = 0.0 if np.isnan(v0) else v0
        elif ind == "A04_Aansl_LT":
            v = parse_num(val_str)
            rec["a04_lt"] = 0.0 if np.isnan(v) else v
            v0 = parse_num(val_0bcm)
            rec["a04_lt_0bcm"] = 0.0 if np.isnan(v0) else v0
        elif ind == "A05_Aansl_hWP_HG":
            v = parse_num(val_str)
            rec["a05_hwp"] = 0.0 if np.isnan(v) else v
            v0 = parse_num(val_0bcm)
            rec["a05_hwp_0bcm"] = 0.0 if np.isnan(v0) else v0
        elif ind == "A06_Aansl_HR_HG":
            v = parse_num(val_str)
            rec["a06_hr"] = 0.0 if np.isnan(v) else v
            v0 = parse_num(val_0bcm)
            rec["a06_hr_0bcm"] = 0.0 if np.isnan(v0) else v0
        elif ind == "H37_Input_elektriciteit_w":
            rec["h37_lnk"] = parse_num(val_str)
            if i_ref23 is not None and i_ref23 < len(p):
                rec["h37_ref23"] = parse_num(p[i_ref23])

    records.extend(by_buurt.values())
    return records


def strategy_family(v01: str) -> str:
    if not v01:
        return "other"
    if v01.startswith("s1"):
        return "s1_all_electric"
    if v01.startswith("s2"):
        return "s2_mt_heatnet"
    if v01.startswith("s3"):
        return "s3_lt_wko"
    if v01.startswith("s4"):
        return "s4_hybrid_gas"
    return "other"


index_url = snakemake.params.index_url
raw_dir = Path(snakemake.params.raw_dir).resolve()
out_parquet = Path(snakemake.output.parquet).resolve()
raw_dir.mkdir(parents=True, exist_ok=True)
out_parquet.parent.mkdir(parents=True, exist_ok=True)

cached_zips = sorted(raw_dir.glob("*.zip"))
if len(cached_zips) >= 300:
    print(f"[fetch_pbl_startanalyse] Reusing {len(cached_zips)} cached municipality ZIPs in {raw_dir}")
    zip_paths = cached_zips
else:
    print(f"[fetch_pbl_startanalyse] Discovering municipal ZIP links at {index_url} ...")
    idx_html = requests.get(index_url, timeout=45).text
    hrefs = sorted(set(re.findall(r'href=["\']([^"\']+\.zip)["\']', idx_html, flags=re.IGNORECASE)))
    zip_urls = [urljoin(index_url, h) for h in hrefs]
    if len(zip_urls) < 300:
        raise RuntimeError(f"Expected ~341 PBL municipality ZIPs, found {len(zip_urls)}")
    print(f"[fetch_pbl_startanalyse] Found {len(zip_urls)} municipality ZIPs; caching in {raw_dir} ...")

    zip_paths = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = {
            pool.submit(download_zip, u, raw_dir / Path(urlsplit(u).path).name): u
            for u in zip_urls
        }
        for fut in as_completed(futs):
            zip_paths.append(fut.result())

all_rows = []
for zp in sorted(zip_paths):
    all_rows.extend(parse_strategy_zip(zp))

bdf = pd.DataFrame(all_rows)
if bdf.empty:
    raise RuntimeError("Parsed 0 buurt records from PBL Startanalyse ZIPs!")

# Prefer non-excluded buurten per wijk when available; fall back to all buurten if all are marked excluded
wk_has_non_excl = bdf.groupby("district_code")["excluded"].transform(lambda s: (~s).any())
bdf_use = bdf[(~bdf["excluded"]) | (~wk_has_non_excl)].copy()
bdf_use["fam"] = bdf_use["v01"].map(strategy_family)
bdf_use["w_dw"] = bdf_use["dwellings"].fillna(0.0).clip(lower=0.0)
bdf_use["h37_w_lnk"] = bdf_use["h37_lnk"] * bdf_use["w_dw"]
bdf_use["h37_w_ref23"] = bdf_use["h37_ref23"] * bdf_use["w_dw"]

agg = (
    bdf_use.groupby("district_code", as_index=False)
    .agg(
        municipality_code=("municipality_code", "first"),
        pbl_buurt_count=("buurt_code", "count"),
        pbl_dwellings=("w_dw", "sum"),
        pbl_weq=("weq", "sum"),
        pbl_a01_gas=("a01_gas", "sum"),
        pbl_a02_ewp=("a02_ewp", "sum"),
        pbl_a03_mt=("a03_mt", "sum"),
        pbl_a04_lt=("a04_lt", "sum"),
        pbl_a05_hwp=("a05_hwp", "sum"),
        pbl_a06_hr=("a06_hr", "sum"),
        pbl_0bcm_a01_gas=("a01_gas_0bcm", "sum"),
        pbl_0bcm_a02_ewp=("a02_ewp_0bcm", "sum"),
        pbl_0bcm_a03_mt=("a03_mt_0bcm", "sum"),
        pbl_0bcm_a04_lt=("a04_lt_0bcm", "sum"),
        pbl_0bcm_a05_hwp=("a05_hwp_0bcm", "sum"),
        pbl_0bcm_a06_hr=("a06_hr_0bcm", "sum"),
        _h37_w_lnk=("h37_w_lnk", "sum"),
        _h37_w_ref23=("h37_w_ref23", "sum"),
    )
)

tot_conn = (
    agg["pbl_a01_gas"]
    + agg["pbl_a02_ewp"]
    + agg["pbl_a03_mt"]
    + agg["pbl_a04_lt"]
    + agg["pbl_a05_hwp"]
    + agg["pbl_a06_hr"]
)
denom = tot_conn.where(tot_conn > 0, np.nan)
agg["pbl_ewp_share_2050"] = (agg["pbl_a02_ewp"] / denom).clip(0.0, 1.0)
agg["pbl_mt_share_2050"] = (agg["pbl_a03_mt"] / denom).clip(0.0, 1.0)
agg["pbl_lt_share_2050"] = (agg["pbl_a04_lt"] / denom).clip(0.0, 1.0)
agg["pbl_hwp_share_2050"] = (agg["pbl_a05_hwp"] / denom).clip(0.0, 1.0)

tot_conn_0bcm = (
    agg["pbl_0bcm_a01_gas"]
    + agg["pbl_0bcm_a02_ewp"]
    + agg["pbl_0bcm_a03_mt"]
    + agg["pbl_0bcm_a04_lt"]
    + agg["pbl_0bcm_a05_hwp"]
    + agg["pbl_0bcm_a06_hr"]
)
denom_0bcm = tot_conn_0bcm.where(tot_conn_0bcm > 0, np.nan)
agg["pbl_0bcm_ewp_share_2050"] = (agg["pbl_0bcm_a02_ewp"] / denom_0bcm).clip(0.0, 1.0)
agg["pbl_0bcm_mt_share_2050"] = (agg["pbl_0bcm_a03_mt"] / denom_0bcm).clip(0.0, 1.0)
agg["pbl_0bcm_lt_share_2050"] = (agg["pbl_0bcm_a04_lt"] / denom_0bcm).clip(0.0, 1.0)
agg["pbl_0bcm_hwp_share_2050"] = (agg["pbl_0bcm_a05_hwp"] / denom_0bcm).clip(0.0, 1.0)
agg["pbl_h37_elec_lnk_gj"] = agg["_h37_w_lnk"] / agg["pbl_dwellings"].where(agg["pbl_dwellings"] > 0, np.nan)
agg["pbl_h37_elec_ref23_gj"] = agg["_h37_w_ref23"] / agg["pbl_dwellings"].where(agg["pbl_dwellings"] > 0, np.nan)
agg = agg.drop(columns=["_h37_w_lnk", "_h37_w_ref23"])

# Dominant strategy family per wijk (weighted by dwellings)
fam_dw = bdf_use.groupby(["district_code", "fam"], as_index=False)["w_dw"].sum()
dom_fam = fam_dw.sort_values(["district_code", "w_dw"], ascending=[True, False]).drop_duplicates("district_code")
agg = agg.merge(dom_fam[["district_code", "fam"]].rename(columns={"fam": "pbl_strategy_2050"}), on="district_code", how="left")
agg = agg.sort_values("district_code").reset_index(drop=True)

agg.to_parquet(out_parquet, index=False)
print(
    f"[fetch_pbl_startanalyse] Saved {len(agg):,} districts ({int(agg['pbl_dwellings'].sum()):,} dwellings) "
    f"from {len(zip_paths)} municipalities -> {out_parquet}"
)
print(agg["pbl_strategy_2050"].value_counts(dropna=False).to_string())

import time
from pathlib import Path
import requests

url = snakemake.params.url
pc6_geo_year = int(snakemake.params.year)
raw_zip = Path(snakemake.output.raw_zip).resolve()
raw_zip.parent.mkdir(parents=True, exist_ok=True)
tmp = raw_zip.with_suffix(".zip.part")

sess = requests.Session()
sess.headers.update({"User-Agent": "Mozilla/5.0 (TUDelft-V2G-NL-Pipeline)"})

head = sess.head(url, timeout=20, allow_redirects=True)
tot = int(head.headers.get("Content-Length", 0))
print(f"[CBS PC6 Geo {pc6_geo_year}] Downloading {url} ({tot / 1e6:.1f} MB) with Range resume...", flush=True)

for attempt in range(25):
    existing = tmp.stat().st_size if tmp.exists() else 0
    if tot > 0 and existing >= tot:
        break
    headers = {"Range": f"bytes={existing}-"} if existing > 0 else {}
    mode = "ab" if existing > 0 else "wb"
    if existing > 0:
        print(f"[CBS PC6 Geo {pc6_geo_year}] Resuming at {existing / 1e6:.1f}/{tot / 1e6:.1f} MB (attempt {attempt + 1})...", flush=True)
    try:
        with sess.get(url, headers=headers, stream=True, timeout=25) as r:
            if r.status_code == 200 and existing > 0:
                existing = 0
                mode = "wb"
            elif r.status_code not in (200, 206):
                r.raise_for_status()
            got = existing
            next_pct = ((got * 100) // tot // 10 + 1) * 10 if tot > 0 else 100
            with open(tmp, mode) as f:
                for chunk in r.iter_content(chunk_size=256 * 1024):
                    if chunk:
                        f.write(chunk)
                        got += len(chunk)
                        if tot > 0 and got * 100 >= tot * next_pct:
                            print(f"[CBS PC6 Geo {pc6_geo_year}] {got / 1e6:.1f}/{tot / 1e6:.1f} MB ({next_pct}%)", flush=True)
                            next_pct += 10
        if tot == 0 or (tmp.exists() and tmp.stat().st_size >= tot):
            break
    except Exception as e:
        print(f"[CBS PC6 Geo {pc6_geo_year}] Stream interrupted at {tmp.stat().st_size / 1e6:.1f} MB ({type(e).__name__}), retrying...", flush=True)
        time.sleep(min(10, 1 + attempt))

if tot > 0 and (not tmp.exists() or tmp.stat().st_size < tot):
    raise RuntimeError(f"Incomplete download: {tmp.stat().st_size if tmp.exists() else 0} / {tot}")

tmp.replace(raw_zip)
print(f"[CBS PC6 Geo {pc6_geo_year}] Saved {raw_zip.name} ({raw_zip.stat().st_size / 1e6:.2f} MB)", flush=True)

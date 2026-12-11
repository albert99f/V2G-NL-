import time
from pathlib import Path
import requests

url = snakemake.params.url
label = snakemake.params.label
out_path = Path(snakemake.output[0]).resolve()
out_path.parent.mkdir(parents=True, exist_ok=True)

sess = requests.Session()
sess.headers.update({"User-Agent": "Mozilla/5.0 (TUDelft-V2G-NL-Pipeline)"})

print(f"[KV:{label}] Downloading {url} ...")
for attempt in range(4):
    try:
        with sess.get(url, stream=True, timeout=180) as r:
            if r.status_code in (401, 403, 429):
                raise PermissionError(
                    f"[KV:{label}] Portal blocked automated download (HTTP {r.status_code}). "
                    f"Download manually from {url} -> {out_path}"
                )
            r.raise_for_status()
            tmp = out_path.with_suffix(out_path.suffix + ".part")
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
            tmp.replace(out_path)
        break
    except PermissionError:
        raise
    except Exception:
        if attempt == 3:
            raise
        time.sleep(2 ** attempt)

print(f"[KV:{label}] Saved {out_path.name} ({out_path.stat().st_size / 1e6:.2f} MB)")

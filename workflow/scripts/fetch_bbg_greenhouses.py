import json
import sys
import time
from pathlib import Path
import geopandas as gpd
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dso_utils import ensure_rd_new

ogc_url = snakemake.params.url
cql_filter = snakemake.params.cql_filter
year = int(snakemake.params.year)
page_size = int(snakemake.params.page_size)

out_gpkg = Path(snakemake.output.gpkg)
out_meta = Path(snakemake.output.meta)
out_gpkg.parent.mkdir(parents=True, exist_ok=True)
out_meta.parent.mkdir(parents=True, exist_ok=True)

sess = requests.Session()
sess.headers.update({"User-Agent": "Mozilla/5.0 (TUDelft-V2G-NL-Pipeline)"})

frames = []
next_url = ogc_url
next_params = {
    "limit": str(page_size),
    "filter": cql_filter,
    "filter-lang": "cql2-text",
    "f": "json",
}
total_dl = 0
print(f"[BBG {year}] Fetching Glastuinbouw via OGC API: {ogc_url} ...", flush=True)
while next_url:
    data = None
    for attempt in range(4):
        try:
            r = sess.get(next_url, params=next_params, timeout=60)
            r.raise_for_status()
            data = r.json()
            break
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)

    feats = data.get("features", [])
    if not feats:
        break
    part = gpd.GeoDataFrame.from_features(feats, crs="EPSG:4326")
    frames.append(part)
    total_dl += len(feats)
    print(f"[BBG {year}] Downloaded {total_dl:,} polygons...", flush=True)

    nxt = next((l["href"] for l in data.get("links", []) if l.get("rel") == "next"), None)
    next_url = nxt
    next_params = None  # next href already embeds cursor & filter params

if not frames:
    raise RuntimeError(f"PDOK BBG OGC API returned 0 features for filter: {cql_filter}")

gdf = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs="EPSG:4326")
gdf = ensure_rd_new(gdf)
gdf = gdf[gdf.geometry.notna() & (~gdf.geometry.is_empty)].copy()
gdf.columns = [c.lower() if c != "geometry" else c for c in gdf.columns]

gdf.to_file(out_gpkg, layer="bbg_glastuinbouw", driver="GPKG")

area_km2 = float(gdf.geometry.area.sum() / 1e6)
meta = {
    "source": f"CBS Bestand Bodemgebruik {year} (PDOK OGC API Features)",
    "ogc_url": ogc_url,
    "filter": cql_filter,
    "valid_polygon_rows": int(len(gdf)),
    "total_area_km2": round(area_km2, 2),
}
out_meta.write_text(json.dumps(meta, indent=2), encoding="utf-8")
print(f"[BBG {year}] Saved {len(gdf):,} Glastuinbouw polygons ({area_km2:.1f} km2) -> {out_gpkg}", flush=True)

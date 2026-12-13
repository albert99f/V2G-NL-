import json
import sys
import time
from pathlib import Path
import geopandas as gpd
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dso_utils import ensure_rd_new

layer_url = snakemake.params.url.rstrip("/")
page_size = int(snakemake.params.page_size)
out_gpkg = Path(snakemake.output.gpkg)
out_meta = Path(snakemake.output.meta)
out_gpkg.parent.mkdir(parents=True, exist_ok=True)
out_meta.parent.mkdir(parents=True, exist_ok=True)

sess = requests.Session()
sess.headers.update({"User-Agent": "Mozilla/5.0 (TUDelft-V2G-NL-Pipeline)"})

frames = []
offset = 0
print(f"[Capaciteitskaart v2] Fetching from {layer_url} ...", flush=True)
while True:
    params = {
        "where": "voedingsgebied_naam <> '0'",
        "outFields": "*",
        "maxAllowableOffset": "0.0002",
        "orderByFields": "OBJECTID ASC",
        "resultOffset": str(offset),
        "resultRecordCount": str(page_size),
        "f": "geojson",
    }
    data = None
    for attempt in range(4):
        try:
            r = sess.get(f"{layer_url}/query", params=params, timeout=60)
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
    offset += len(feats)
    print(f"[Capaciteitskaart v2] Downloaded {offset:,} features...", flush=True)
    if len(feats) < page_size and not data.get("exceededTransferLimit", False):
        break

if not frames:
    raise RuntimeError("Capaciteitskaart FeatureServer returned 0 features")

gdf = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs="EPSG:4326")
gdf = ensure_rd_new(gdf)
gdf = gdf[gdf.geometry.notna() & (~gdf.geometry.is_empty)].copy()

for col in ["afname", "opwek", "unieke_verzoeken_invoeding", "unieke_verzoeken_afname", "wachtrij_invoeding", "wachtrij_afname"]:
    if col in gdf.columns:
        gdf[col] = pd.to_numeric(gdf[col], errors="coerce")

gdf.to_file(out_gpkg, layer="capaciteitskaart", driver="GPKG")

meta = {
    "source": "Netbeheer Nederland Capaciteitskaart Elektriciteitsnet v2 (ArcGIS FeatureServer)",
    "url": layer_url,
    "total_features": int(len(gdf)),
    "valid_named_feeders": int(gdf["voedingsgebied_naam"].fillna("").astype(str).str.strip().ne("0").sum())
    if "voedingsgebied_naam" in gdf.columns
    else int(len(gdf)),
}
out_meta.write_text(json.dumps(meta, indent=2), encoding="utf-8")
print(f"[Capaciteitskaart v2] Saved {len(gdf):,} polygons -> {out_gpkg}", flush=True)

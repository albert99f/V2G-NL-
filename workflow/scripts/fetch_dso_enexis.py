import re
import sys
import time
from pathlib import Path
import geopandas as gpd
import requests
from shapely.geometry import shape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dso_utils import ensure_rd_new, to_canonical_points, summarise_attributes, write_standard_gpkg

wfs_url = snakemake.params.wfs_url
layer_name = snakemake.params.layer_name
audit_layers = list(snakemake.params.audit_layers)
allowed_omschrijving = list(snakemake.params.allowed_omschrijving)
allowed_status = list(snakemake.params.allowed_status)
page_size = int(snakemake.params.page_size)
out_gpkg = snakemake.output.gpkg
out_meta = snakemake.output.meta

sess = requests.Session()
sess.headers.update({"User-Agent": "Mozilla/5.0 (TUDelft-V2G-NL-Pipeline)"})

def req_with_retry(params):
    for attempt in range(4):
        try:
            r = sess.get(wfs_url, params=params, timeout=120)
            r.raise_for_status()
            return r
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)

# 1. Audit hit counts across Enexis station layers
wfs_layer_hits = {}
for lyr in audit_layers:
    try:
        r = req_with_retry({
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": lyr,
            "resultType": "hits",
        })
        m = re.search(r'numberMatched="(\d+)"', r.text)
        wfs_layer_hits[lyr] = int(m.group(1)) if m else "unknown"
    except Exception as e:
        wfs_layer_hits[lyr] = f"error: {e}"

# 2. Paginated GeoJSON download in EPSG:28992
rows = []
geoms = []
start_index = 0
total_matched = None

while True:
    r = req_with_retry({
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": layer_name,
        "outputFormat": "application/json",
        "srsName": "EPSG:28992",
        "count": str(page_size),
        "startIndex": str(start_index),
    })
    data = r.json()
    if total_matched is None:
        total_matched = data.get("totalFeatures") or data.get("numberMatched")
    feats = data.get("features", [])
    if not feats:
        break
    for f in feats:
        g = f.get("geometry")
        if g is None:
            continue
        rows.append(f.get("properties") or {})
        geoms.append(shape(g))
    start_index += len(feats)
    if len(feats) < page_size:
        break
    if isinstance(total_matched, int) and start_index >= total_matched:
        break

gdf = gpd.GeoDataFrame(rows, geometry=geoms)
gdf = ensure_rd_new(gdf)

raw_count = int(len(gdf))
unique_fids = int(gdf["fid"].nunique()) if "fid" in gdf.columns else None
if "fid" in gdf.columns and unique_fids < raw_count:
    gdf = gdf.drop_duplicates(subset=["fid"], keep="first").copy()

raw_breakdown = {}
if {"omschrijving", "currentstatus"}.issubset(gdf.columns):
    grp = gdf.groupby(["omschrijving", "currentstatus"], dropna=False).size()
    raw_breakdown = {f"{k[0]} | {k[1]}": int(v) for k, v in grp.items()}
    gdf = gdf[
        gdf["omschrijving"].isin(allowed_omschrijving)
        & gdf["currentstatus"].isin(allowed_status)
    ].copy()

attr_summary = summarise_attributes(gdf)
gdf, geom_types, dropped_empty = to_canonical_points(gdf)

gdf["dso"] = "Enexis"
gdf["source_layer"] = layer_name
gdf["station_type_raw"] = (
    gdf["omschrijving"].astype("string") if "omschrijving" in gdf.columns else None
)

meta = {
    "dso": "Enexis",
    "endpoint": wfs_url,
    "layer_name": layer_name,
    "wfs_layer_hits": wfs_layer_hits,
    "total_matched": total_matched,
    "raw_downloaded_count": raw_count,
    "unique_fids": unique_fids,
    "raw_breakdown": raw_breakdown,
    "filter_omschrijving": allowed_omschrijving,
    "filter_status": allowed_status,
    "downloaded_count": int(len(gdf)),
    "dropped_empty_geom": dropped_empty,
    "orig_geom_types": geom_types,
    "attributes": attr_summary,
}
write_standard_gpkg(gdf, out_gpkg, meta, out_meta)
print(f"[Enexis] Saved {len(gdf):,} / {raw_count:,} filtered substations ({layer_name}) -> {out_gpkg}")

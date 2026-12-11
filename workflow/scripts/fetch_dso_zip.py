import sys
import tempfile
import zipfile
from pathlib import Path
import geopandas as gpd
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dso_utils import ensure_rd_new, to_canonical_points, summarise_attributes, extract_station_type, write_standard_gpkg

dso_label = snakemake.params.dso_label
dso_key = snakemake.params.dso_key
sources = list(snakemake.params.sources)
out_gpkg = snakemake.output.gpkg
out_meta = snakemake.output.meta

raw_dir = Path("data/raw/dso")
raw_dir.mkdir(parents=True, exist_ok=True)
headers = {"User-Agent": "Mozilla/5.0 (TUDelft-V2G-NL-Pipeline)"}

parts = []
source_meta = []

for src in sources:
    name = src["name"]
    url = src["url"]
    shp_match = (src.get("shp_match") or "").lower()
    zip_path = raw_dir / f"{dso_key}_{name}.zip"

    r = requests.get(url, headers=headers, timeout=120)
    r.raise_for_status()
    zip_path.write_bytes(r.content)

    with tempfile.TemporaryDirectory() as tmpdir:
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(tmpdir)
        shp_files = list(Path(tmpdir).rglob("*.shp"))
        if shp_match:
            matched = [p for p in shp_files if shp_match in p.name.lower()]
        else:
            matched = shp_files
        if not matched:
            raise FileNotFoundError(
                f"[{dso_label}/{name}] No .shp matching '{shp_match}' in {[p.name for p in shp_files]}"
            )
        shp_path = matched[0]
        gdf = gpd.read_file(shp_path)

    gdf = ensure_rd_new(gdf)
    attr_summary = summarise_attributes(gdf)
    gdf, geom_types, dropped_empty = to_canonical_points(gdf)

    gdf["dso"] = dso_label
    gdf["source_layer"] = f"{name}:{shp_path.name}"
    gdf["station_type_raw"] = extract_station_type(gdf)

    source_meta.append({
        "name": name,
        "url": url,
        "shapefile": shp_path.name,
        "count": int(len(gdf)),
        "dropped_empty_geom": dropped_empty,
        "orig_geom_types": geom_types,
        "attributes": attr_summary,
    })
    parts.append(gdf[["dso", "source_layer", "orig_geom_type", "station_type_raw", "geometry"]])

# Check spatial overlap if combining multiple archives (e.g., Stedin main + Zeeland)
dedup_info = {}
if len(parts) > 1:
    base = parts[0].reset_index(drop=True)
    combined = [base]
    for idx in range(1, len(parts)):
        extra = parts[idx].reset_index(drop=True)
        extra["_row_id"] = range(len(extra))
        near = gpd.sjoin_nearest(
            extra[["_row_id", "geometry"]],
            base[["geometry"]],
            how="left",
            max_distance=5.0,
            distance_col="dist_m",
        )
        near_5m = int(near["dist_m"].notna().sum())
        dup_ids = set(near.loc[near["dist_m"].notna() & (near["dist_m"] <= 2.0), "_row_id"].tolist())
        extra_clean = extra[~extra["_row_id"].isin(dup_ids)].drop(columns=["_row_id"])
        dedup_info[sources[idx]["name"]] = {
            "within_5m_of_primary": near_5m,
            "dropped_within_2m": len(dup_ids),
            "kept": int(len(extra_clean)),
        }
        combined.append(extra_clean)
    merged = gpd.GeoDataFrame(pd.concat(combined, ignore_index=True), crs="EPSG:28992")
else:
    merged = parts[0].reset_index(drop=True)

meta = {
    "dso": dso_label,
    "total_count": int(len(merged)),
    "sources": source_meta,
    "cross_source_dedup": dedup_info,
}
write_standard_gpkg(merged, out_gpkg, meta, out_meta)
print(f"[{dso_label}] Saved {len(merged):,} substations -> {out_gpkg}")

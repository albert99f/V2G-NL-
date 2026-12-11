import json
import sys
import tempfile
import time
import zipfile
from pathlib import Path
import geopandas as gpd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dso_utils import ensure_rd_new

url = snakemake.params.url
ibis_year = int(snakemake.params.year)
raw_zip = Path(snakemake.output.raw_zip).resolve()
out_gpkg = Path(snakemake.output.gpkg).resolve()
out_meta = Path(snakemake.output.meta).resolve()

raw_zip.parent.mkdir(parents=True, exist_ok=True)
out_gpkg.parent.mkdir(parents=True, exist_ok=True)
out_meta.parent.mkdir(parents=True, exist_ok=True)

sess = requests.Session()
sess.headers.update({"User-Agent": "Mozilla/5.0 (TUDelft-V2G-NL-Pipeline)"})

print(f"[IBIS {ibis_year}] Downloading {url} ...")
for attempt in range(4):
    try:
        with sess.get(url, stream=True, timeout=180) as r:
            r.raise_for_status()
            with open(raw_zip, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
        break
    except Exception:
        if attempt == 3:
            raise
        time.sleep(2 ** attempt)

print(f"[IBIS {ibis_year}] Saved archive {raw_zip.name} ({raw_zip.stat().st_size / 1e6:.2f} MB)")


def extract_geo_source(archive_path: Path, target_dir: Path) -> Path:
    """Extract GeoPackage or Shapefile from archive (supports one nested ZIP level)."""
    with zipfile.ZipFile(archive_path, "r") as zf:
        zf.extractall(target_dir)

    for ext in ("*.gpkg", "*.shp"):
        found = list(target_dir.rglob(ext))
        if found:
            return found[0]

    for nested_zip in target_dir.rglob("*.zip"):
        nested_dir = target_dir / nested_zip.stem
        nested_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(nested_zip, "r") as nzf:
            nzf.extractall(nested_dir)
        for ext in ("*.gpkg", "*.shp"):
            found = list(nested_dir.rglob(ext))
            if found:
                return found[0]

    raise FileNotFoundError(f"No .gpkg or .shp found inside {archive_path}")


with tempfile.TemporaryDirectory() as tmpdir:
    geo_path = extract_geo_source(raw_zip, Path(tmpdir))
    print(f"[IBIS {ibis_year}] Reading {geo_path.name} ...")
    gdf = gpd.read_file(geo_path)

raw_rows = int(len(gdf))
gdf = ensure_rd_new(gdf)
gdf = gdf[gdf.geometry.notna() & (~gdf.geometry.is_empty)].copy()

invalid_before = int((~gdf.geometry.is_valid).sum())
if invalid_before > 0:
    gdf["geometry"] = gdf.geometry.make_valid()

keep_cols = [
    c
    for c in [
        "rin_nummer",
        "jaar",
        "plan_naam",
        "kern_naam",
        "gemeentenaam",
        "provincienaam",
        "plan_fase",
        "werklocatie_type",
        "status",
    ]
    if c in gdf.columns
]
out = gdf[keep_cols + ["geometry"]].copy()
for c in keep_cols:
    out[c] = out[c].astype("string")

out.to_file(out_gpkg, layer="industrial_estates", driver="GPKG")

total_area_km2 = float(out.geometry.area.sum() / 1e6)
prov_counts = (
    out["provincienaam"].fillna("NULL").value_counts().to_dict()
    if "provincienaam" in out.columns
    else {}
)
fase_counts = (
    out["plan_fase"].fillna("NULL").value_counts().to_dict()
    if "plan_fase" in out.columns
    else {}
)

meta = {
    "source": f"BIJ12 IBIS {ibis_year}",
    "url": url,
    "ibis_year": ibis_year,
    "raw_rows": raw_rows,
    "valid_polygon_rows": int(len(out)),
    "invalid_geometries_repaired": invalid_before,
    "total_area_km2": round(total_area_km2, 2),
    "crs": "EPSG:28992",
    "plan_fase_counts": fase_counts,
    "province_counts": prov_counts,
}
out_meta.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
print(
    f"[IBIS {ibis_year}] Saved {len(out):,} industrial estate polygons "
    f"({total_area_km2:,.1f} km2, EPSG:28992) -> {out_gpkg}"
)

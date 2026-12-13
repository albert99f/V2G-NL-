import sys
import tempfile
import time
import zipfile
from pathlib import Path
import geopandas as gpd
import pandas as pd
import pyogrio
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dso_utils import ensure_rd_new

url = snakemake.params.url
pc6_geo_year = int(snakemake.params.year)
ibis_path = Path(snakemake.input.ibis).resolve()
raw_zip = Path(snakemake.output.raw_zip).resolve()
out_parquet = Path(snakemake.output.parquet).resolve()

raw_zip.parent.mkdir(parents=True, exist_ok=True)
out_parquet.parent.mkdir(parents=True, exist_ok=True)

sess = requests.Session()
sess.headers.update({"User-Agent": "Mozilla/5.0 (TUDelft-V2G-NL-Pipeline)"})

print(f"[CBS PC6 Geo {pc6_geo_year}] Downloading {url} ...")
for attempt in range(4):
    try:
        with sess.get(url, stream=True, timeout=300) as r:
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

print(f"[CBS PC6 Geo {pc6_geo_year}] Saved {raw_zip.name} ({raw_zip.stat().st_size / 1e6:.2f} MB)")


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
    layers = [row[0] for row in pyogrio.list_layers(geo_path)]
    pc6_layers = [lyr for lyr in layers if "pc6" in lyr.lower() or "postcode" in lyr.lower()]
    layer_name = pc6_layers[0] if pc6_layers else layers[0]
    info = pyogrio.read_info(geo_path, layer=layer_name)
    fields = list(info.get("fields", []))
    pc6_col = next(
        (c for c in fields if c.lower() in ("postcode6", "pc6", "postcode")),
        next((c for c in fields if "pc6" in c.lower() or "postcode" in c.lower()), None),
    )
    if pc6_col is None:
        raise RuntimeError(f"Could not find PC6 column in {geo_path.name} ({layer_name}): {fields}")

    print(f"[CBS PC6 Geo {pc6_geo_year}] Reading {geo_path.name} layer='{layer_name}' col='{pc6_col}' ...")
    pc6_gdf = gpd.read_file(geo_path, layer=layer_name, columns=[pc6_col])

pc6_gdf = ensure_rd_new(pc6_gdf)
pc6_gdf = pc6_gdf[pc6_gdf.geometry.notna() & (~pc6_gdf.geometry.is_empty)].copy()
pc6_gdf["pc6"] = (
    pc6_gdf[pc6_col]
    .astype(str)
    .str.strip()
    .str.upper()
    .str.replace(" ", "", regex=False)
)
pc6_gdf = pc6_gdf[pc6_gdf["pc6"].str.len() == 6].copy()
pc6_gdf["geometry"] = pc6_gdf.geometry.representative_point()
pc6_gdf = pc6_gdf[pc6_gdf.geometry.notna() & (~pc6_gdf.geometry.is_empty)].copy()

ibis = gpd.read_file(ibis_path)[["geometry"]]
ibis = ensure_rd_new(ibis)

joined = gpd.sjoin(
    pc6_gdf[["pc6", "geometry"]],
    ibis[["geometry"]],
    how="left",
    predicate="intersects",
)
joined["in_industrial_estate"] = joined["index_right"].notna()
res = (
    joined.groupby("pc6", as_index=False)["in_industrial_estate"]
    .any()
    .sort_values("pc6")
    .reset_index(drop=True)
)
res.to_parquet(out_parquet, index=False)

n_tot = len(res)
n_ibis = int(res["in_industrial_estate"].sum())
print(
    f"[CBS PC6 Geo {pc6_geo_year}] Saved {n_tot:,} unique PC6 -> "
    f"{n_ibis:,} ({n_ibis / max(1, n_tot) * 100:.2f}%) inside IBIS industrial estates -> {out_parquet}"
)

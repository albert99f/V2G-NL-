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

pc6_geo_year = int(snakemake.params.year)
ibis_path = Path(snakemake.input.ibis).resolve()
gh_path = Path(snakemake.input.greenhouses).resolve()
raw_zip = Path(snakemake.input.raw_zip).resolve()
out_parquet = Path(snakemake.output.parquet).resolve()

out_parquet.parent.mkdir(parents=True, exist_ok=True)
print(f"[CBS PC6 Geo {pc6_geo_year}] Reading cached archive {raw_zip.name} ({raw_zip.stat().st_size / 1e6:.2f} MB)...", flush=True)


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

gh = gpd.read_file(gh_path)[["geometry"]]
gh = ensure_rd_new(gh)

joined_ind = gpd.sjoin(
    pc6_gdf[["pc6", "geometry"]],
    ibis[["geometry"]],
    how="left",
    predicate="intersects",
)
joined_ind["in_ibis"] = joined_ind["index_right"].notna()
res_ind = joined_ind.groupby("pc6", as_index=False)["in_ibis"].any()

joined_gh = gpd.sjoin(
    pc6_gdf[["pc6", "geometry"]],
    gh[["geometry"]],
    how="left",
    predicate="intersects",
)
joined_gh["in_greenhouse"] = joined_gh["index_right"].notna()
res_gh = joined_gh.groupby("pc6", as_index=False)["in_greenhouse"].any()

res = res_ind.merge(res_gh, on="pc6", how="inner")
res["in_industrial_estate"] = res["in_ibis"] | res["in_greenhouse"]
res = res.sort_values("pc6").reset_index(drop=True)
res.to_parquet(out_parquet, index=False)

n_tot = len(res)
n_ibis = int(res["in_ibis"].sum())
n_gh = int(res["in_greenhouse"].sum())
n_comb = int(res["in_industrial_estate"].sum())
print(
    f"[CBS PC6 Geo {pc6_geo_year}] Saved {n_tot:,} unique PC6 -> "
    f"IBIS={n_ibis:,}, BBG_GH={n_gh:,}, combined={n_comb:,} ({n_comb / max(1, n_tot) * 100:.2f}%) -> {out_parquet}"
)

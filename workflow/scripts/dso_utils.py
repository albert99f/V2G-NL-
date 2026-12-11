import json
from pathlib import Path
import geopandas as gpd
import pandas as pd
from shapely.geometry import Point


TYPE_CANDIDATES = [
    "FUNCTIE_HOOFDGROEP",
    "STATIONTYPE",
    "STATION_TYPE",
    "SUBTYPE",
    "TYPE",
    "SOORT",
    "FUNCTIE",
    "CATEGORIE",
    "SPANNINGSN",
    "SPANNINGSNIVEAU",
    "STATUS",
]


def ensure_rd_new(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Ensure GeoDataFrame is in EPSG:28992 (RD New)."""
    if gdf.empty:
        return gdf.set_crs("EPSG:28992", allow_override=True)
    if gdf.crs is None:
        minx, miny, maxx, maxy = gdf.total_bounds
        if 0 <= minx <= 350000 and 280000 <= maxy <= 680000:
            gdf = gdf.set_crs("EPSG:28992")
        else:
            gdf = gdf.set_crs("EPSG:4326").to_crs("EPSG:28992")
    elif str(gdf.crs).upper() != "EPSG:28992":
        gdf = gdf.to_crs("EPSG:28992")
    return gdf


def to_canonical_points(gdf: gpd.GeoDataFrame) -> tuple[gpd.GeoDataFrame, dict, int]:
    """Convert point/polygon/closed-line footprints to a single point in EPSG:28992."""
    gdf = gdf[gdf.geometry.notna() & (~gdf.geometry.is_empty)].copy()
    dropped_empty = 0

    geom_types = gdf.geometry.geom_type.value_counts().to_dict()

    def _to_pt(geom):
        gt = geom.geom_type
        if gt == "Point":
            return geom
        if gt in ("Polygon", "MultiPolygon"):
            return geom.representative_point()
        return geom.centroid

    gdf["orig_geom_type"] = gdf.geometry.geom_type
    gdf["geometry"] = gdf.geometry.apply(_to_pt)
    valid = gdf.geometry.notna() & (~gdf.geometry.is_empty)
    dropped_empty = int((~valid).sum())
    gdf = gdf[valid].copy()
    return gdf, geom_types, dropped_empty


def summarise_attributes(df: pd.DataFrame) -> dict:
    """Capture non-geometry column names and compact value counts for QA auditing."""
    summary = {}
    for col in df.columns:
        if col == "geometry":
            continue
        s = df[col].dropna()
        nunq = int(s.nunique())
        if nunq == 0:
            summary[col] = {"non_null": 0, "nunique": 0}
        elif nunq <= 15:
            vc = s.astype(str).value_counts().head(15).to_dict()
            summary[col] = {"non_null": int(len(s)), "nunique": nunq, "values": vc}
        else:
            summary[col] = {
                "non_null": int(len(s)),
                "nunique": nunq,
                "sample": [str(x) for x in s.head(3).tolist()],
            }
    return summary


def extract_station_type(df: pd.DataFrame) -> pd.Series:
    upper_map = {c.upper(): c for c in df.columns if c != "geometry"}
    for cand in TYPE_CANDIDATES:
        if cand in upper_map:
            col = upper_map[cand]
            return df[col].astype("string")
    return pd.Series([pd.NA] * len(df), index=df.index, dtype="string")


def write_standard_gpkg(gdf: gpd.GeoDataFrame, out_gpkg: str, meta: dict, out_meta: str) -> None:
    Path(out_gpkg).parent.mkdir(parents=True, exist_ok=True)
    Path(out_meta).parent.mkdir(parents=True, exist_ok=True)
    keep = ["dso", "source_layer", "orig_geom_type", "station_type_raw", "geometry"]
    gdf[keep].to_file(out_gpkg, layer="substations", driver="GPKG")
    Path(out_meta).write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

import sys
import time
from pathlib import Path
import geopandas as gpd
import requests
from shapely.geometry import Point

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dso_utils import summarise_attributes, extract_station_type, write_standard_gpkg

url = snakemake.params.feature_layer_url.rstrip("/")
page_size = int(snakemake.params.page_size)
out_gpkg = snakemake.output.gpkg
out_meta = snakemake.output.meta

sess = requests.Session()
sess.headers.update({"User-Agent": "Mozilla/5.0 (TUDelft-V2G-NL-Pipeline)"})

def get_json(endpoint, params):
    for attempt in range(4):
        try:
            r = sess.get(endpoint, params=params, timeout=45)
            r.raise_for_status()
            data = r.json()
            if "error" in data:
                raise RuntimeError(f"ArcGIS error: {data['error']}")
            return data
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)

count_resp = get_json(f"{url}/query", {"where": "1=1", "returnCountOnly": "true", "f": "json"})
expected_count = int(count_resp["count"])

rows = []
geoms = []
last_oid = -1

while True:
    data = get_json(
        f"{url}/query",
        {
            "where": f"OBJECTID > {last_oid}",
            "orderByFields": "OBJECTID ASC",
            "outFields": "*",
            "outSR": "28992",
            "resultRecordCount": str(page_size),
            "f": "json",
        },
    )
    feats = data.get("features", [])
    if not feats:
        break
    for f in feats:
        attrs = f.get("attributes", {})
        g = f.get("geometry") or {}
        if "x" in g and "y" in g and g["x"] is not None and g["y"] is not None:
            rows.append(attrs)
            geoms.append(Point(float(g["x"]), float(g["y"])))
        oid = attrs.get("OBJECTID")
        if oid is not None and int(oid) > last_oid:
            last_oid = int(oid)
    if len(feats) < page_size:
        break

gdf = gpd.GeoDataFrame(rows, geometry=geoms, crs="EPSG:28992")
attr_summary = summarise_attributes(gdf)

gdf["dso"] = "Liander"
gdf["source_layer"] = "Liander_Open_Data_Elektra/FeatureServer/642 (Middenspanningsstation)"
gdf["orig_geom_type"] = gdf.geometry.geom_type
gdf["station_type_raw"] = extract_station_type(gdf)

meta = {
    "dso": "Liander",
    "endpoint": url,
    "expected_server_count": expected_count,
    "downloaded_count": int(len(gdf)),
    "orig_geom_types": gdf["orig_geom_type"].value_counts().to_dict(),
    "attributes": attr_summary,
}
write_standard_gpkg(gdf, out_gpkg, meta, out_meta)
print(f"[Liander] Saved {len(gdf):,} / {expected_count:,} substations -> {out_gpkg}")

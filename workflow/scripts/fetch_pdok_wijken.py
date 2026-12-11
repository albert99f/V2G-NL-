from pathlib import Path
from urllib.parse import urljoin
import xml.etree.ElementTree as ET
import zipfile
import geopandas as gpd
import pyogrio
import requests

atom_url = snakemake.params.atom_url
raw_gpkg = Path(snakemake.output.raw_gpkg).resolve()
wijken_gpkg = Path(snakemake.output.wijken_gpkg).resolve()
raw_gpkg.parent.mkdir(parents=True, exist_ok=True)
wijken_gpkg.parent.mkdir(parents=True, exist_ok=True)


def find_download_urls(url: str, depth: int = 0, seen: set[str] | None = None) -> list[str]:
    """Walk PDOK ATOM feed (up to 2 levels) and collect GeoPackage / ZIP download links."""
    seen = seen or set()
    if url in seen:
        return []
    seen.add(url)

    resp = requests.get(url, timeout=60)
    resp.raise_for_status()
    root = ET.fromstring(resp.content)

    downloads = []
    subfeeds = []
    for elem in root.iter():
        if elem.tag.endswith("link"):
            rel = elem.attrib.get("rel", "").lower()
            href = elem.attrib.get("href", "")
            ltype = elem.attrib.get("type", "").lower()
            if not href or rel == "self":
                continue
            full_href = urljoin(url, href)
            low = full_href.lower().split("?")[0]
            if low.endswith(".gpkg") or low.endswith(".zip") or "geopackage" in ltype:
                downloads.append(full_href)
            elif low.endswith(".xml") and depth < 2:
                subfeeds.append(full_href)

    if not downloads and subfeeds:
        for sf in subfeeds:
            downloads.extend(find_download_urls(sf, depth=depth + 1, seen=seen))

    return list(dict.fromkeys(downloads))


def choose_best_url(urls: list[str]) -> str:
    clean = [(u, u.lower().split("?")[0]) for u in urls]
    for u, low in clean:
        if low.endswith(".gpkg"):
            return u
    for u, low in clean:
        if low.endswith(".zip") and "gpkg" in low:
            return u
    for u, low in clean:
        if low.endswith(".zip"):
            return u
    raise RuntimeError(f"No .gpkg or .zip download link found in PDOK ATOM feed: {urls}")


def stream_download(url: str, dest: Path) -> None:
    print(f"[fetch_pdok_wijken] Downloading {url} ...")
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
    print(f"[fetch_pdok_wijken] Saved {dest.name} ({dest.stat().st_size / 1e6:.1f} MB)")


urls = find_download_urls(atom_url)
download_url = choose_best_url(urls)

if download_url.lower().split("?")[0].endswith(".zip"):
    tmp_zip = raw_gpkg.with_suffix(".zip")
    stream_download(download_url, tmp_zip)
    with zipfile.ZipFile(tmp_zip, "r") as zf:
        gpkg_members = [m for m in zf.namelist() if m.lower().endswith(".gpkg")]
        if not gpkg_members:
            raise RuntimeError(f"ZIP archive did not contain a .gpkg file: {zf.namelist()}")
        with zf.open(gpkg_members[0]) as src, open(raw_gpkg, "wb") as dst:
            while True:
                buf = src.read(1024 * 1024)
                if not buf:
                    break
                dst.write(buf)
    tmp_zip.unlink(missing_ok=True)
else:
    stream_download(download_url, raw_gpkg)

layers = [row[0] for row in pyogrio.list_layers(raw_gpkg)]
wijk_layers = [lyr for lyr in layers if "wijk" in lyr.lower()]
if not wijk_layers:
    raise RuntimeError(f"Could not find a 'wijken' layer in {raw_gpkg}. Available layers: {layers}")
wijk_layer = wijk_layers[0]
print(f"[fetch_pdok_wijken] Reading layer '{wijk_layer}' from {raw_gpkg.name}")

gdf = gpd.read_file(raw_gpkg, layer=wijk_layer)

col_map = {c.lower(): c for c in gdf.columns}
code_col = next((col_map[k] for k in ["wijkcode", "wk_code", "statcode"] if k in col_map), None)
name_col = next((col_map[k] for k in ["wijknaam", "wk_naam", "statnaam"] if k in col_map), None)
gm_code_col = next((col_map[k] for k in ["gemeentecode", "gm_code"] if k in col_map), None)
gm_name_col = next((col_map[k] for k in ["gemeentenaam", "gm_naam"] if k in col_map), None)
water_col = col_map.get("water")

if code_col is None:
    raise RuntimeError(f"Could not locate district code column in {list(gdf.columns)}")

if water_col is not None:
    before = len(gdf)
    gdf = gdf[gdf[water_col].astype(str).str.upper() != "JA"].copy()
    print(f"[fetch_pdok_wijken] Filtered water=='JA': {before:,} -> {len(gdf):,} polygons")

out = gpd.GeoDataFrame(
    {
        "district_code": gdf[code_col].astype(str).str.strip(),
        "district_name_pdok": gdf[name_col].astype("string").str.strip() if name_col else None,
        "municipality_code_pdok": gdf[gm_code_col].astype("string").str.strip() if gm_code_col else None,
        "municipality_name_pdok": gdf[gm_name_col].astype("string").str.strip() if gm_name_col else None,
    },
    geometry=gdf.geometry,
    crs=gdf.crs,
)

if out.crs is None:
    out = out.set_crs(epsg=28992)
elif out.crs.to_epsg() != 28992:
    out = out.to_crs(epsg=28992)

out = out.sort_values("district_code").reset_index(drop=True)
out.to_file(wijken_gpkg, layer="wijken", driver="GPKG")
print(f"[fetch_pdok_wijken] Wrote {len(out):,} districts (EPSG:28992) to {wijken_gpkg}")

import json
from pathlib import Path
import tempfile
import zipfile
import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd
import pyogrio

dso_gpkgs = list(snakemake.input.dso_gpkgs)
dso_metas = list(snakemake.input.dso_metas)
industrial_path = snakemake.input.industrial_estates
industrial_meta_path = snakemake.input.industrial_meta
greenhouse_path = snakemake.input.greenhouses
greenhouse_meta_path = snakemake.input.greenhouses_meta
pdok_path = snakemake.input.pdok
cbs_path = snakemake.input.cbs
elaad_path = snakemake.input.elaad
pc6_geo_zip = Path(snakemake.input.pc6_geo).resolve()
nearest_max_m = float(snakemake.params.nearest_fallback_max_m)
cbs_year = snakemake.params.cbs_year

out_gpkg = snakemake.output.substations_gpkg
out_parquet = snakemake.output.district_counts
out_qa = snakemake.output.qa_report

# 1. Load and combine all 5 DSOs
frames = [gpd.read_file(p) for p in dso_gpkgs]
stations = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs="EPSG:28992")
stations["station_uid"] = [
    f"{d.lower().replace(' ', '_')}_{i:06d}" for i, d in enumerate(stations["dso"], start=1)
]

# 2. Load PDOK wijken & IBIS industrial estate polygons (EPSG:28992)
wijken = gpd.read_file(pdok_path)[["district_code", "district_name_pdok", "municipality_name_pdok", "geometry"]]
if str(wijken.crs).upper() != "EPSG:28992":
    wijken = wijken.to_crs("EPSG:28992")

industrial = gpd.read_file(industrial_path)
if str(industrial.crs).upper() != "EPSG:28992":
    industrial = industrial.to_crs("EPSG:28992")

greenhouses = gpd.read_file(greenhouse_path)
if str(greenhouses.crs).upper() != "EPSG:28992":
    greenhouses = greenhouses.to_crs("EPSG:28992")

# 3. Three-step deterministic spatial join to CBS districts (within -> intersects boundary -> nearest <= 100m)
j1 = gpd.sjoin(stations[["station_uid", "geometry"]], wijken[["district_code", "geometry"]], how="left", predicate="within")
j1 = j1.drop_duplicates(subset=["station_uid"], keep="first")
assigned = j1.loc[j1["district_code"].notna(), ["station_uid", "district_code"]].copy()
assigned["join_method"] = "within"

rem_ids = set(stations["station_uid"]) - set(assigned["station_uid"])
if rem_ids:
    s_rem = stations[stations["station_uid"].isin(rem_ids)][["station_uid", "geometry"]]
    j2 = gpd.sjoin(s_rem, wijken[["district_code", "geometry"]], how="left", predicate="intersects")
    j2 = j2.drop_duplicates(subset=["station_uid"], keep="first")
    a2 = j2.loc[j2["district_code"].notna(), ["station_uid", "district_code"]].copy()
    a2["join_method"] = "intersects_boundary"
    assigned = pd.concat([assigned, a2], ignore_index=True)

rem_ids = set(stations["station_uid"]) - set(assigned["station_uid"])
if rem_ids:
    s_rem = stations[stations["station_uid"].isin(rem_ids)][["station_uid", "geometry"]]
    j3 = gpd.sjoin_nearest(
        s_rem,
        wijken[["district_code", "geometry"]],
        how="left",
        max_distance=nearest_max_m,
        distance_col="dist_m",
    )
    j3 = j3.drop_duplicates(subset=["station_uid"], keep="first")
    a3 = j3.loc[j3["district_code"].notna(), ["station_uid", "district_code"]].copy()
    a3["join_method"] = f"nearest_{int(nearest_max_m)}m"
    assigned = pd.concat([assigned, a3], ignore_index=True)

stations = stations.merge(assigned, on="station_uid", how="left")
stations["join_method"] = stations["join_method"].fillna("unmatched")

# 4. Tag substations inside IBIS industrial/business estates
#    Preserve Enexis's native public/private distinction (fetch_dso_enexis already filters to
#    Netstation + Klantstation met medegebruik); exclude non-Enexis stations inside industrial
#    estates from estimated public LV counts.
ind_cols = [c for c in ["rin_nummer", "plan_naam"] if c in industrial.columns]
ind_join = gpd.sjoin(
    stations[["station_uid", "geometry"]],
    industrial[ind_cols + ["geometry"]],
    how="left",
    predicate="intersects",
)
ind_join = ind_join.drop_duplicates(subset=["station_uid"], keep="first")
ind_flag = pd.DataFrame({
    "station_uid": ind_join["station_uid"],
    "in_industrial_estate": ind_join["index_right"].notna(),
    "industrial_estate_rin": ind_join["rin_nummer"].astype("string") if "rin_nummer" in ind_join.columns else pd.NA,
    "industrial_estate_name": ind_join["plan_naam"].astype("string") if "plan_naam" in ind_join.columns else pd.NA,
})
stations = stations.merge(ind_flag, on="station_uid", how="left")
stations["in_industrial_estate"] = stations["in_industrial_estate"].fillna(False).astype(bool)

gh_join = gpd.sjoin(
    stations[["station_uid", "geometry"]],
    greenhouses[["geometry"]],
    how="left",
    predicate="intersects",
)
gh_join = gh_join.drop_duplicates(subset=["station_uid"], keep="first")
gh_flag = pd.DataFrame({
    "station_uid": gh_join["station_uid"],
    "in_greenhouse": gh_join["index_right"].notna(),
})
stations = stations.merge(gh_flag, on="station_uid", how="left")
stations["in_greenhouse"] = stations["in_greenhouse"].fillna(False).astype(bool)

is_enexis = stations["dso"].eq("Enexis")
stations["is_public_lv_est"] = is_enexis | ((~stations["in_industrial_estate"]) & (~stations["in_greenhouse"]))
stations["public_lv_source"] = "non_enexis_outside_industrial_greenhouse"
stations.loc[is_enexis, "public_lv_source"] = "enexis_native_public"
stations.loc[(~is_enexis) & stations["in_industrial_estate"], "public_lv_source"] = "non_enexis_in_industrial_excluded"
stations.loc[(~is_enexis) & (~stations["in_industrial_estate"]) & stations["in_greenhouse"], "public_lv_source"] = "non_enexis_in_greenhouse_excluded"

Path(out_gpkg).parent.mkdir(parents=True, exist_ok=True)
stations.to_file(out_gpkg, layer="substations", driver="GPKG")

# 5. Aggregate raw and filtered public LV counts per CBS district
cbs = pd.read_parquet(cbs_path)[
    ["district_code", "district_name", "municipality_name", "households_total", "dwelling_stock"]
]
con = duckdb.connect()
elaad_dso = con.execute(
    f"SELECT DISTINCT district_code, dso AS dso_elaadnl FROM read_parquet('{elaad_path}')"
).df()

matched = stations[stations["district_code"].notna()].copy()
matched_pub = matched[matched["is_public_lv_est"]].copy()

tot = matched.groupby("district_code").size().rename("n_substations_total")
pub_tot = matched_pub.groupby("district_code").size().rename("n_substations_public_est")
ind_excl = (
    matched[(~matched["is_public_lv_est"]) & matched["in_industrial_estate"]]
    .groupby("district_code")
    .size()
    .rename("n_substations_industrial_excluded")
)
gh_excl = (
    matched[(~matched["is_public_lv_est"]) & (~matched["in_industrial_estate"]) & matched["in_greenhouse"]]
    .groupby("district_code")
    .size()
    .rename("n_substations_greenhouse_excluded")
)

by_dso = matched.pivot_table(
    index="district_code", columns="dso", values="station_uid", aggfunc="count", fill_value=0
)
rename_map = {
    "Liander": "n_substations_liander",
    "Enexis": "n_substations_enexis",
    "Stedin": "n_substations_stedin",
    "Coteq": "n_substations_coteq",
    "Westland Infra": "n_substations_westland",
}
by_dso = by_dso.rename(columns=rename_map)
for col in rename_map.values():
    if col not in by_dso.columns:
        by_dso[col] = 0

dist = cbs.merge(elaad_dso, on="district_code", how="left")
dist = (
    dist.merge(tot, on="district_code", how="left")
    .merge(pub_tot, on="district_code", how="left")
    .merge(ind_excl, on="district_code", how="left")
    .merge(gh_excl, on="district_code", how="left")
    .merge(by_dso, on="district_code", how="left")
)
count_cols = [
    "n_substations_total",
    "n_substations_public_est",
    "n_substations_industrial_excluded",
    "n_substations_greenhouse_excluded",
] + list(rename_map.values())
for col in count_cols:
    dist[col] = dist[col].fillna(0).astype("int64")

dist["has_rendo_coverage_gap"] = dist["dso_elaadnl"].fillna("").str.contains("Rendo", case=False)

nz_pub = dist["n_substations_public_est"] > 0
nz_raw = dist["n_substations_total"] > 0
dist["households_per_substation"] = pd.NA
dist["dwellings_per_substation"] = pd.NA
dist["households_per_substation_raw"] = pd.NA
dist.loc[nz_pub, "households_per_substation"] = (
    dist.loc[nz_pub, "households_total"] / dist.loc[nz_pub, "n_substations_public_est"]
)
dist.loc[nz_pub, "dwellings_per_substation"] = (
    dist.loc[nz_pub, "dwelling_stock"] / dist.loc[nz_pub, "n_substations_public_est"]
)
dist.loc[nz_raw, "households_per_substation_raw"] = (
    dist.loc[nz_raw, "households_total"] / dist.loc[nz_raw, "n_substations_total"]
)
for col in ["households_per_substation", "dwellings_per_substation", "households_per_substation_raw"]:
    dist[col] = pd.to_numeric(dist[col], errors="coerce")

# 5b. Option 3 PC6 proximity audit + Option 2 75m-smoothed empirical Station CV
with tempfile.TemporaryDirectory() as tmpdir:
    with zipfile.ZipFile(pc6_geo_zip, "r") as zf:
        zf.extractall(tmpdir)
    gpkg_hits = list(Path(tmpdir).rglob("*.gpkg"))
    if not gpkg_hits:
        raise FileNotFoundError(f"No .gpkg found inside {pc6_geo_zip}")
    pc6_gpkg = gpkg_hits[0]
    layers = [row[0] for row in pyogrio.list_layers(pc6_gpkg)]
    pc6_layer = next((lyr for lyr in layers if "pc6" in lyr.lower() or "postcode" in lyr.lower()), layers[0])
    pc6_all = gpd.read_file(
        pc6_gpkg,
        layer=pc6_layer,
        columns=["postcode6", "aantal_part_huishoudens", "geometry"],
    )
if str(pc6_all.crs).upper() != "EPSG:28992":
    pc6_all = pc6_all.to_crs("EPSG:28992")
pc6_all["hh"] = (
    pd.to_numeric(pc6_all["aantal_part_huishoudens"], errors="coerce")
    .replace(-99997, np.nan)
    .fillna(0.0)
    .clip(lower=0.0)
)
pc6_res = pc6_all[pc6_all["hh"] > 0].copy()

pub_st = stations[stations["is_public_lv_est"]].copy().reset_index(drop=True)
# Voronoi residential PC6 centroid -> nearest public-est substation
pc6_cent = pc6_res[["hh", "geometry"]].copy()
pc6_cent["geometry"] = pc6_cent.geometry.centroid
jn_c = gpd.sjoin_nearest(pc6_cent, pub_st[["geometry"]], how="left", distance_col="c_dist")
jn_c = jn_c.groupby(level=0).first()
pub_st["hh_vor"] = pub_st.index.map(jn_c.groupby("index_right")["hh"].sum()).fillna(0.0)

# Option 3 proximity audit (distance to nearest populated PC6 polygon & ANY PC6 polygon)
jn_p = gpd.sjoin_nearest(pub_st[["geometry"]], pc6_res[["geometry"]], how="left", distance_col="dist_res_poly_m")
pub_st["dist_res_poly_m"] = jn_p.groupby(level=0)["dist_res_poly_m"].first()
jn_any = gpd.sjoin_nearest(pub_st[["geometry"]], pc6_all[["geometry"]], how="left", distance_col="dist_any_poly_m")
pub_st["dist_any_poly_m"] = jn_any.groupby(level=0)["dist_any_poly_m"].first()

iso_cnt = (
    pub_st[pub_st["district_code"].notna() & (pub_st["dist_res_poly_m"] > 300.0)]
    .groupby("district_code")
    .size()
    .rename("n_substations_isolated_gt300m_res")
)

# Option 2 75m co-located twin smoothing within same district + damped empirical CV
buf75 = pub_st[["district_code", "hh_vor", "geometry"]].copy()
buf75["geometry"] = buf75.geometry.buffer(75.0)
nb = gpd.sjoin(pub_st[["district_code", "geometry"]], buf75, how="inner", predicate="within")
nb = nb[nb["district_code_left"] == nb["district_code_right"]]
pub_st["hh_sm"] = nb.groupby(nb.index)["hh_vor"].mean()

def _raw_pc6_cv(grp: pd.DataFrame) -> float:
    x = grp["hh_sm"].to_numpy(dtype=float)
    x = x[x > 0]
    if len(x) < 3 or x.mean() <= 0:
        return np.nan
    return float(x.std(ddof=1) / x.mean())

pc6_cv_series = (
    pub_st[pub_st["district_code"].notna()]
    .groupby("district_code")
    .apply(_raw_pc6_cv, include_groups=False)
    .rename("station_cv_pc6_raw")
)

dist = dist.merge(iso_cnt, on="district_code", how="left").merge(pc6_cv_series, on="district_code", how="left")
dist["n_substations_isolated_gt300m_res"] = dist["n_substations_isolated_gt300m_res"].fillna(0).astype("int64")

ref_mask = (
    (dist["households_total"] >= 10)
    & (~dist["has_rendo_coverage_gap"])
    & (dist["households_per_substation"] >= 10)
    & (dist["households_per_substation"] <= 400)
)
med_raw = float(dist.loc[ref_mask, "station_cv_pc6_raw"].median())
dist["station_cv_emp"] = np.where(
    dist["station_cv_pc6_raw"].notna(),
    np.clip(0.30 + 0.35 * (dist["station_cv_pc6_raw"] - med_raw), 0.18, 0.45),
    0.30,
).round(3)
dist["station_cv_pc6_raw"] = dist["station_cv_pc6_raw"].round(3)

dist.to_parquet(out_parquet, index=False)

# 6. Build comprehensive QA report
ind_meta = json.loads(Path(industrial_meta_path).read_text(encoding="utf-8"))
gh_meta = json.loads(Path(greenhouse_meta_path).read_text(encoding="utf-8"))
lines = []
lines.append(f"=== DSO MV/LV SUBSTATIONS & SPATIAL JOIN QA (CBS YEAR {cbs_year}) ===")
lines.append(f"Total stations loaded (5 DSOs): {len(stations):,}")
lines.append(
    f"Estimated public LV stations:   {int(stations['is_public_lv_est'].sum()):,} "
    f"(excluded non-Enexis in IBIS/BBG greenhouse: {int((~stations['is_public_lv_est']).sum()):,})"
)
lines.append(
    f"Industrial estate layer:        {ind_meta.get('source')} "
    f"({ind_meta.get('valid_polygon_rows', 0):,} polygons, {ind_meta.get('total_area_km2', 0):,.1f} km2)"
)
lines.append(
    f"Greenhouse layer:               {gh_meta.get('source')} "
    f"({gh_meta.get('valid_polygon_rows', 0):,} polygons, {gh_meta.get('total_area_km2', 0):,.1f} km2)"
)
lines.append("")
lines.append("--- 1. PER-DSO COUNTS, INDUSTRIAL/GREENHOUSE TAGGING & JOIN METHODS ---")
for dso_name, grp in stations.groupby("dso", sort=False):
    jm = grp["join_method"].value_counts().to_dict()
    n_tot = len(grp)
    n_in_ind = int(grp["in_industrial_estate"].sum())
    n_in_gh = int(grp["in_greenhouse"].sum())
    n_excl = int((~grp["is_public_lv_est"]).sum())
    n_pub = int(grp["is_public_lv_est"].sum())
    note = " (native public filter preserved)" if dso_name == "Enexis" else ""
    lines.append(
        f"  {dso_name:<16} raw={n_tot:>6,} | in_ibis={n_in_ind:>5,} | in_bbg_gh={n_in_gh:>4,} | "
        f"excl={n_excl:>5,} ({n_excl/n_tot*100:>4.1f}%) | public_est={n_pub:>6,}{note} | {jm}"
    )

lines.append("")
lines.append("--- 2. DSO SOURCE METADATA & ATTRIBUTE AUDIT ---")
for mp in dso_metas:
    m = json.loads(Path(mp).read_text(encoding="utf-8"))
    lines.append(f"  [{m.get('dso')}]")
    if "wfs_layer_hits" in m:
        lines.append(f"    Enexis WFS hits: {m['wfs_layer_hits']}")
    if "cross_source_dedup" in m and m["cross_source_dedup"]:
        lines.append(f"    Cross-source dedup: {m['cross_source_dedup']}")
    if "sources" in m:
        for s in m["sources"]:
            lines.append(f"    source={s['name']} ({s['shapefile']}): n={s['count']:,} | geom={s['orig_geom_types']}")
            for k, v in list(s.get("attributes", {}).items())[:8]:
                lines.append(f"      attr {k}: {v}")
    else:
        lines.append(f"    geom={m.get('orig_geom_types')} | downloaded={m.get('downloaded_count')}")
        for k, v in list(m.get("attributes", {}).items())[:8]:
            lines.append(f"      attr {k}: {v}")

lines.append("")
lines.append(f"--- 3. DISTRICT COVERAGE CHECK ({len(dist):,} CBS DISTRICTS) ---")
zero_raw = dist[dist["n_substations_total"] == 0]
zero_pub = dist[dist["n_substations_public_est"] == 0]
only_ind = dist[(dist["n_substations_total"] > 0) & (dist["n_substations_public_est"] == 0)]
zero_rendo = zero_raw[zero_raw["has_rendo_coverage_gap"]]
zero_other = zero_raw[~zero_raw["has_rendo_coverage_gap"]]
lines.append(f"  Districts with >= 1 raw substation:       {(dist['n_substations_total'] > 0).sum():,} / {len(dist):,}")
lines.append(f"  Districts with >= 1 public_est station:   {(dist['n_substations_public_est'] > 0).sum():,} / {len(dist):,}")
lines.append(f"  Districts with 0 raw substations:         {len(zero_raw):,}")
lines.append(f"    of which Rendo / Enexis-Rendo:          {len(zero_rendo):,} (expected open-data gap)")
lines.append(f"    of which non-Rendo:                     {len(zero_other):,}")
lines.append(f"  Districts with only industrial stations:  {len(only_ind):,} (raw > 0, public_est == 0)")
if len(only_ind) > 0:
    lines.append("    Top 10 industrial-only districts by raw stations:")
    for _, r in only_ind.sort_values("n_substations_total", ascending=False).head(10).iterrows():
        lines.append(
            f"      {r['district_code']} | {r['municipality_name']} - {r['district_name']} "
            f"| dso={r['dso_elaadnl']} | hh={r['households_total']} | raw_st={r['n_substations_total']}"
        )

lines.append("")
lines.append("--- 4. HOUSEHOLDS PER SUBSTATION (PUBLIC_EST SANITY CHECK BY ELAADNL DSO) ---")
valid_hh = dist[(dist["n_substations_public_est"] > 0) & (dist["households_total"] > 0)]
for dso_name, grp in valid_hh.groupby("dso_elaadnl"):
    if len(grp) < 3:
        continue
    med = grp["households_per_substation"].median()
    q25 = grp["households_per_substation"].quantile(0.25)
    q75 = grp["households_per_substation"].quantile(0.75)
    tot_hh = grp["households_total"].sum()
    tot_st_pub = grp["n_substations_public_est"].sum()
    tot_st_raw = grp["n_substations_total"].sum()
    lines.append(
        f"  {dso_name:<22} districts={len(grp):>4} | raw={tot_st_raw:>6,} -> pub={tot_st_pub:>6,} | "
        f"overall_hh/st={tot_hh/tot_st_pub:>5.1f} | median={med:>5.1f} (IQR {q25:.1f}-{q75:.1f})"
    )

lines.append("")
lines.append("--- 5. PC6 PROXIMITY AUDIT (OPTION 3) & EMPIRICAL STATION CV (OPTION 2) ---")
z_pub = pub_st[pub_st["hh_vor"] == 0]
c_0m = int((z_pub["dist_res_poly_m"] == 0).sum())
c_100 = int(((z_pub["dist_res_poly_m"] > 0) & (z_pub["dist_res_poly_m"] <= 100)).sum())
c_300 = int(((z_pub["dist_res_poly_m"] > 100) & (z_pub["dist_res_poly_m"] <= 300)).sum())
c_gt300 = int((z_pub["dist_res_poly_m"] > 300).sum())
c_gt300_any = int((z_pub["dist_any_poly_m"] > 300).sum())
lines.append(f"  Public-est stations: {len(pub_st):,} | 0-hh Voronoi: {len(z_pub):,} ({len(z_pub)/len(pub_st)*100:.1f}%)")
lines.append(f"    Inside populated PC6 (0 m, twin/dense): {c_0m:>6,} ({c_0m/max(1,len(z_pub))*100:.1f}%)")
lines.append(f"    1-100 m from populated PC6:             {c_100:>6,} ({c_100/max(1,len(z_pub))*100:.1f}%)")
lines.append(f"    100-300 m from populated PC6:           {c_300:>6,} ({c_300/max(1,len(z_pub))*100:.1f}%)")
lines.append(f"    >300 m from populated PC6:              {c_gt300:>6,} ({c_gt300/max(1,len(z_pub))*100:.1f}%) [>300m from ANY PC6: {c_gt300_any}]")
lines.append("  Per-DSO proximity vs. Enexis native public benchmark (retained in public_est):")
for dso_name, g in pub_st.groupby("dso"):
    n_g = len(g)
    gt100 = (g["dist_res_poly_m"] > 100).mean() * 100
    gt300 = (g["dist_res_poly_m"] > 300).mean() * 100
    gt300_n = int((g["dist_res_poly_m"] > 300).sum())
    any300_n = int((g["dist_any_poly_m"] > 300).sum())
    lines.append(
        f"    {dso_name:<16} n={n_g:>6,} | >100m_res={gt100:4.1f}% | >300m_res={gt300:4.1f}% ({gt300_n:>4,}) | >300m_anyPC6={any300_n}"
    )
cv_q = dist.loc[ref_mask, "station_cv_emp"].quantile([0.05, 0.25, 0.50, 0.75, 0.95]).round(3).to_dict()
lines.append(
    f"  Empirical Station CV (OK ref n={int(ref_mask.sum())}, med_raw={med_raw:.3f}, "
    f"valid raw={int(dist.loc[ref_mask, 'station_cv_pc6_raw'].notna().sum())}): {cv_q}"
)

Path(out_qa).write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"[QA] Written -> {out_qa}")

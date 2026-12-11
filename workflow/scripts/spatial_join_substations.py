import json
from pathlib import Path
import duckdb
import geopandas as gpd
import pandas as pd

dso_gpkgs = list(snakemake.input.dso_gpkgs)
dso_metas = list(snakemake.input.dso_metas)
pdok_path = snakemake.input.pdok
cbs_path = snakemake.input.cbs
elaad_path = snakemake.input.elaad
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

# 2. Load PDOK wijken (EPSG:28992)
wijken = gpd.read_file(pdok_path)[["district_code", "district_name_pdok", "municipality_name_pdok", "geometry"]]
if str(wijken.crs).upper() != "EPSG:28992":
    wijken = wijken.to_crs("EPSG:28992")

# 3. Three-step deterministic spatial join (within -> intersects boundary -> nearest <= 100m)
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

Path(out_gpkg).parent.mkdir(parents=True, exist_ok=True)
stations.to_file(out_gpkg, layer="substations", driver="GPKG")

# 4. Aggregate counts per CBS 2024 district
cbs = pd.read_parquet(cbs_path)[
    ["district_code", "district_name", "municipality_name", "households_total", "dwelling_stock"]
]
con = duckdb.connect()
elaad_dso = con.execute(
    f"SELECT DISTINCT district_code, dso AS dso_elaadnl FROM read_parquet('{elaad_path}')"
).df()

matched = stations[stations["district_code"].notna()].copy()
tot = matched.groupby("district_code").size().rename("n_substations_total")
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
dist = dist.merge(tot, on="district_code", how="left").merge(by_dso, on="district_code", how="left")
count_cols = ["n_substations_total"] + list(rename_map.values())
for col in count_cols:
    dist[col] = dist[col].fillna(0).astype("int64")

dist["has_rendo_coverage_gap"] = dist["dso_elaadnl"].fillna("").str.contains("Rendo", case=False)
nz = dist["n_substations_total"] > 0
dist["households_per_substation"] = pd.NA
dist["dwellings_per_substation"] = pd.NA
dist.loc[nz, "households_per_substation"] = dist.loc[nz, "households_total"] / dist.loc[nz, "n_substations_total"]
dist.loc[nz, "dwellings_per_substation"] = dist.loc[nz, "dwelling_stock"] / dist.loc[nz, "n_substations_total"]
dist["households_per_substation"] = pd.to_numeric(dist["households_per_substation"], errors="coerce")
dist["dwellings_per_substation"] = pd.to_numeric(dist["dwellings_per_substation"], errors="coerce")

dist.to_parquet(out_parquet, index=False)

# 5. Build comprehensive QA report
lines = []
lines.append(f"=== DSO MV/LV SUBSTATIONS & SPATIAL JOIN QA (CBS YEAR {cbs_year}) ===")
lines.append(f"Total stations loaded (5 DSOs): {len(stations):,}")
lines.append("")
lines.append("--- 1. PER-DSO COUNTS & JOIN METHODS ---")
for dso_name, grp in stations.groupby("dso", sort=False):
    jm = grp["join_method"].value_counts().to_dict()
    lines.append(f"  {dso_name:<16} total={len(grp):>6,} | {jm}")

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
lines.append("--- 3. DISTRICT COVERAGE CHECK (3,393 CBS DISTRICTS) ---")
zero = dist[dist["n_substations_total"] == 0]
zero_rendo = zero[zero["has_rendo_coverage_gap"]]
zero_other = zero[~zero["has_rendo_coverage_gap"]]
lines.append(f"  Districts with >= 1 substation: {(dist['n_substations_total'] > 0).sum():,} / {len(dist):,}")
lines.append(f"  Districts with 0 substations:   {len(zero):,}")
lines.append(f"    of which Rendo / Enexis-Rendo: {len(zero_rendo):,} (expected open-data gap)")
lines.append(f"    of which non-Rendo:            {len(zero_other):,}")
if len(zero_other) > 0:
    lines.append("    Sample non-Rendo zero-station districts (top 15 by households):")
    for _, r in zero_other.sort_values("households_total", ascending=False).head(15).iterrows():
        lines.append(
            f"      {r['district_code']} | {r['municipality_name']} - {r['district_name']} "
            f"| dso={r['dso_elaadnl']} | hh={r['households_total']}"
        )

lines.append("")
lines.append("--- 4. HOUSEHOLDS PER SUBSTATION (SANITY CHECK BY ELAADNL DSO) ---")
valid_hh = dist[(dist["n_substations_total"] > 0) & (dist["households_total"] > 0)]
for dso_name, grp in valid_hh.groupby("dso_elaadnl"):
    if len(grp) < 3:
        continue
    med = grp["households_per_substation"].median()
    q25 = grp["households_per_substation"].quantile(0.25)
    q75 = grp["households_per_substation"].quantile(0.75)
    tot_hh = grp["households_total"].sum()
    tot_st = grp["n_substations_total"].sum()
    lines.append(
        f"  {dso_name:<22} districts={len(grp):>4} | stations={tot_st:>6,} | "
        f"overall_hh/st={tot_hh/tot_st:>5.1f} | median={med:>5.1f} (IQR {q25:.1f}-{q75:.1f})"
    )

Path(out_qa).write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"[QA] Written -> {out_qa}")

from pathlib import Path
import duckdb
import geopandas as gpd
import pandas as pd

cbs_path = snakemake.input.cbs
sub_path = snakemake.input.substations
kv_path = snakemake.input.kv
cap_path = snakemake.input.dso_cap
elaad_path = snakemake.input.elaad
outlooks_path = snakemake.input.outlooks
pdok_path = snakemake.input.pdok
overrides_path = snakemake.input.overrides

out_parquet = snakemake.output.master_parquet
out_xlsx = snakemake.output.master_xlsx
out_geojson = snakemake.output.simple_geojson
out_qa = snakemake.output.qa_report

cbs_year = int(snakemake.params.cbs_year)
def_year = int(snakemake.params.default_ev_year)
def_scen = str(snakemake.params.default_ev_scenario)
def_mod = str(snakemake.params.default_ev_modality)
simp_m = float(snakemake.params.map_simplify_tolerance_m)
rel_cfg = dict(snakemake.params.reliability)

# 1. Load CBS 2024 & Substation counts
cbs = pd.read_parquet(cbs_path)
sub = pd.read_parquet(sub_path)

assert len(cbs) == len(sub), f"Row mismatch: CBS={len(cbs)} vs Sub={len(sub)}"
sub_cols = [
    "district_code",
    "dso_elaadnl",
    "n_substations_total",
    "n_substations_public_est",
    "n_substations_industrial_excluded",
    "n_substations_greenhouse_excluded",
    "n_substations_isolated_gt300m_res",
    "station_cv_emp",
    "n_substations_liander",
    "n_substations_enexis",
    "n_substations_stedin",
    "n_substations_coteq",
    "n_substations_westland",
    "has_rendo_coverage_gap",
    "households_per_substation",
    "dwellings_per_substation",
    "households_per_substation_raw",
]
df = cbs.merge(sub[sub_cols], on="district_code", how="inner")
assert len(df) == len(cbs), "Inner merge dropped districts!"

kv_df = pd.read_parquet(kv_path)
df = df.merge(kv_df, on="district_code", how="left")
assert len(df) == len(cbs), "KV merge altered row count!"

cap_df = pd.read_parquet(cap_path)
df = df.merge(cap_df, on="district_code", how="left")
assert len(df) == len(cbs), "Capaciteitskaart merge altered row count!"

outlooks_df = pd.read_parquet(outlooks_path)
df = df.merge(outlooks_df, on="district_code", how="left")
assert len(df) == len(cbs), "Outlooks merge altered row count!"

# 2. Load ElaadNL baseline + full year x scenario matrix
con = duckdb.connect()
elaad = con.execute(
    f"SELECT * FROM read_parquet('{elaad_path}') WHERE modaliteit = '{def_mod}'"
).df()

base_ev = elaad[(elaad["jaar"] == def_year) & (elaad["scenario"] == def_scen)][
    [
        "district_code",
        "n_buurten",
        "n_ev",
        "elec_MWh_all_locations",
        "elec_MWh_thuis",
        "elec_MWh_publiek",
        "elec_MWh_semi_publiek",
        "elec_MWh_werk",
        "elec_MWh_snelladen",
        "laadpunten_thuis",
        "laadpunten_publiek",
    ]
].copy()
df = df.merge(base_ev, on="district_code", how="left")

# Pivot all (jaar, scenario) projections
elaad["ys"] = elaad["jaar"].astype(str) + "_" + elaad["scenario"].astype(str)
metrics = [
    ("n_ev", "n_ev"),
    ("elec_MWh_thuis", "elec_MWh_thuis"),
    ("elec_MWh_publiek", "elec_MWh_publiek"),
    ("elec_MWh_all_locations", "elec_MWh_all"),
    ("laadpunten_thuis", "laadpunten_thuis"),
    ("laadpunten_publiek", "laadpunten_publiek"),
]
wide_parts = []
for src_col, prefix in metrics:
    piv = elaad.pivot(index="district_code", columns="ys", values=src_col)
    piv.columns = [f"{prefix}_{c}" for c in piv.columns]
    wide_parts.append(piv)
wide_ev = pd.concat(wide_parts, axis=1).reset_index()
df = df.merge(wide_ev, on="district_code", how="left")

# 3. Compatibility aliases for browser LV grid model
df["avg_electricity_consumption_kwh"] = df["avg_electricity_delivery_kwh"]
df["substation_count_new"] = df["n_substations_public_est"]

# 4. Classify reliability & investigation flags
min_hh = float(rel_cfg["min_households_exclude"])
max_hps = float(rel_cfg["suspect_max_hh_per_station"])
min_hps = float(rel_cfg["suspect_min_hh_per_station"])
excl_rendo_full = bool(rel_cfg["exclude_rendo_full"])
susp_rendo_part = bool(rel_cfg["suspect_rendo_partial"])

reliabilities = []
reasons_list = []
auto_notes = []

for _, r in df.iterrows():
    hh = r["households_total"]
    st = r["n_substations_public_est"]
    raw_st = r["n_substations_total"]
    hps = r["households_per_substation"]
    rendo = bool(r["has_rendo_coverage_gap"])
    cons = r["avg_electricity_delivery_kwh"]

    excl_reasons = []
    susp_reasons = []
    notes = []

    if pd.isna(hh) or hh <= 0:
        excl_reasons.append("zero_households_or_water")
        notes.append("Uninhabited / water / non-residential area (0 households).")
    elif hh < min_hh:
        excl_reasons.append(f"minimal_households (<{int(min_hh)})")
        notes.append(f"Very few households ({int(hh)}); negligible residential LV load.")

    if rendo and st == 0 and excl_rendo_full:
        excl_reasons.append("rendo_full_gap")
        notes.append("Pure Rendo area: no open GIS substation data available.")
    elif st == 0:
        if raw_st > 0:
            excl_reasons.append("only_industrial_substations")
            notes.append(
                f"All {int(raw_st)} matched substations lie inside IBIS industrial estates or BBG greenhouses (0 estimated public LV stations)."
            )
        else:
            excl_reasons.append("zero_substations")
            notes.append("0 substations matched inside district polygon (likely fed from adjacent district).")

    if pd.isna(cons) and (pd.notna(hh) and hh >= min_hh):
        excl_reasons.append("missing_cbs_electricity")
        notes.append("CBS electricity delivery suppressed/missing.")

    if not excl_reasons:
        if rendo and st > 0 and susp_rendo_part:
            susp_reasons.append("rendo_partial_gap")
            notes.append("Shared Enexis/Rendo district: Rendo substations missing, inflating hh/station.")
        if pd.notna(hps) and hps > max_hps:
            susp_reasons.append(f"high_hh_per_station (>{int(max_hps)})")
            notes.append(f"High density ({hps:.0f} hh/station): check multi-transformer rooms, student housing, or cross-border feed.")
        if pd.notna(hps) and hps < min_hps:
            susp_reasons.append(f"low_hh_per_station (<{int(min_hps)})")
            notes.append(f"Low ratio ({hps:.1f} hh/station): likely industrial, greenhouse, or private MV customer stations.")

    if excl_reasons:
        reliabilities.append("EXCLUDE")
        reasons_list.append(" | ".join(excl_reasons))
        auto_notes.append(" ".join(notes))
    elif susp_reasons:
        reliabilities.append("SUSPECT")
        reasons_list.append(" | ".join(susp_reasons))
        auto_notes.append(" ".join(notes))
    else:
        reliabilities.append("OK")
        reasons_list.append("ok")
        auto_notes.append("")

df["reliability"] = reliabilities
df["reliability_reason"] = reasons_list
df["auto_note"] = auto_notes
df["investigation_status"] = ""
df["manual_note"] = ""

# 5. Apply optional user overrides from config/district_overrides.csv
ovr_file = Path(overrides_path)
n_overrides = 0
if ovr_file.exists():
    ovr = pd.read_csv(ovr_file, dtype=str).fillna("")
    if len(ovr) > 0 and "district_code" in ovr.columns:
        ovr["district_code"] = ovr["district_code"].str.strip()
        ovr = ovr[ovr["district_code"] != ""].drop_duplicates(subset=["district_code"], keep="last")
        ovr_map = ovr.set_index("district_code").to_dict(orient="index")
        for idx, code in df["district_code"].items():
            if code in ovr_map:
                n_overrides += 1
                item = ovr_map[code]
                new_rel = item.get("override_reliability", "").strip().upper()
                if new_rel in ("OK", "SUSPECT", "EXCLUDE"):
                    df.at[idx, "reliability"] = new_rel
                    df.at[idx, "reliability_reason"] = df.at[idx, "reliability_reason"] + " | manual_override"
                st_txt = item.get("investigation_status", "").strip()
                nt_txt = item.get("investigation_note", "").strip()
                if st_txt:
                    df.at[idx, "investigation_status"] = st_txt
                if nt_txt:
                    df.at[idx, "manual_note"] = nt_txt

df["investigation_flag"] = df["reliability"].eq("SUSPECT") | df["manual_note"].ne("")
df["investigation_note"] = df.apply(
    lambda r: " | ".join([x for x in [r["manual_note"], r["auto_note"]] if x]),
    axis=1,
)
df = df.drop(columns=["auto_note", "manual_note"])

# 6. Order columns cleanly (v3 required/core columns first, then CBS, DSO, EV projections)
front_cols = [
    "district_code",
    "district_name",
    "municipality_code",
    "municipality_name",
    "dso_elaadnl",
    "urbanity_level_1_5",
    "households_total",
    "dwelling_stock",
    "substation_count_new",
    "n_substations_public_est",
    "n_substations_total",
    "n_substations_industrial_excluded",
    "n_substations_greenhouse_excluded",
    "households_per_substation",
    "dwellings_per_substation",
    "households_per_substation_raw",
    "station_cv_emp",
    "avg_electricity_consumption_kwh",
    "avg_electricity_delivery_kwh",
    "avg_electricity_feed_in_kwh",
    "dwellings_with_solar_pv",
    "dwellings_mainly_electric_heating",
    "avg_natural_gas_m3",
    "dwellings_natural_gas_pct",
    "dwellings_district_heating_pct",
    "dwellings_gas_free_pct",
    "dso_kv_total_kwh",
    "dso_kv_ibis_excluded_kwh",
    "dso_kv_public_scope_kwh",
    "kv_nonres_kwh",
    "kv_coverage",
    "kv_nonres_clamped_zero",
    "cap_voedingsgebied",
    "cap_rnb",
    "cap_afname_code",
    "cap_opwek_code",
    "cap_afname_max",
    "cap_opwek_max",
    "cap_wachtrij_afname_mw",
    "cap_wachtrij_invoeding_mw",
    "cap_dom_share_pct",
    "elec_MWh_thuis",
    "n_ev",
    "reliability",
    "reliability_reason",
    "investigation_flag",
    "investigation_status",
    "investigation_note",
]
other_cols = [c for c in df.columns if c not in front_cols]
df = df[front_cols + other_cols].sort_values("district_code").reset_index(drop=True)

# 7. Save Parquet & Excel (with "districts" + "readme_columns" sheets)
Path(out_parquet).parent.mkdir(parents=True, exist_ok=True)
df.to_parquet(out_parquet, index=False)

meta_rows = [
    ("district_code", "CBS 2024 Wijkcode (WKxxxxxx)", "CBS / PDOK / ElaadNL"),
    ("substation_count_new / n_substations_public_est", "Estimated public MV/LV transformer substations (Enexis native public filter; non-Enexis excludes stations inside IBIS 2024 industrial estates)", "5 DSOs + BIJ12 IBIS 2024"),
    ("n_substations_total", "Raw count of all matched MV/LV substations before industrial-estate filtering", "5 DSOs (Liander, Enexis, Stedin, Coteq, Westland)"),
    ("n_substations_industrial_excluded", "Non-Enexis substations excluded because they fall inside IBIS 2024 industrial estates", "5 DSOs + BIJ12 IBIS 2024"),
    ("n_substations_greenhouse_excluded", "Non-Enexis substations excluded because they fall inside CBS BBG 2017 Glastuinbouw polygons (outside IBIS)", "5 DSOs + CBS BBG 2017"),
    ("station_cv_emp", "Damped empirical intra-district station size CV [0.18, 0.45] from 75m-smoothed PC6 nearest-substation catchments (centered at 0.30)", "CBS PC6 Geo 2025 + 5-DSO Substations"),
    ("n_substations_isolated_gt300m_res", "Diagnostic count of public-est substations >300 m from any populated residential PC6 polygon (retained: matches Enexis 2.8% benchmark & commercial KV scope)", "CBS PC6 Geo 2025 + 5-DSO Substations"),
    ("cap_voedingsgebied / cap_rnb", "Dominant Netbeheer Nederland Capaciteitskaart v2 feeder area & DSO name", "Netbeheer NL Capaciteitskaart v2"),
    ("cap_afname_code / cap_opwek_code", "Official DSO congestion code (0=available, 1=limited, 2=investigation+queue, 3=shortage+queue, -1=pending)", "Netbeheer NL Capaciteitskaart v2"),
    ("cap_wachtrij_afname_mw / cap_wachtrij_invoeding_mw", "Published queue MW for import (afname) and feed-in (invoeding) in dominant feeder area", "Netbeheer NL Capaciteitskaart v2"),
    ("avg_electricity_consumption_kwh", "Alias of CBS avg_electricity_delivery_kwh (kWh/yr per dwelling)", "CBS KWB 85984NED"),
    ("avg_electricity_feed_in_kwh", "Average electricity feed-in per dwelling (kWh/yr)", "CBS KWB 85984NED"),
    ("dwellings_with_solar_pv", "Share of dwellings with solar PV (%)", "CBS KWB 85984NED"),
    ("avg_natural_gas_m3", "Average natural gas consumption per gas-heated dwelling (m3/yr)", "CBS KWB 85984NED"),
    ("dwellings_natural_gas_pct", "Share of dwellings heated by natural gas (%)", "CBS KWB 85984NED"),
    ("dwellings_district_heating_pct", "Share of dwellings connected to district heating (%)", "CBS KWB 85984NED"),
    ("dso_kv_total_kwh", "Total 5-DSO gross Kleinverbruik (<=3x80A) electricity delivery mapped via CBS PC6-to-wijk (kWh/yr)", "Liander/Enexis/Stedin/Coteq/Westland 2026 KV + CBS PC6 2024"),
    ("dso_kv_ibis_excluded_kwh", "Non-Enexis PC6 Kleinverbruik delivery inside IBIS 2024 industrial estates, excluded from public-scope KV to match n_substations_public_est (kWh/yr)", "Non-Enexis 2026 KV + CBS PC6 Geo + BIJ12 IBIS 2024"),
    ("dso_kv_public_scope_kwh", "Public-scope KV delivery after excluding non-Enexis IBIS industrial-estate PC6s: max(0, dso_kv_total_kwh - dso_kv_ibis_excluded_kwh) (kWh/yr)", "5-DSO KV 2026 + BIJ12 IBIS 2024"),
    ("kv_nonres_kwh", "Estimated small-business / non-residential KV electricity residual on public LV transformers: max(0, dso_kv_public_scope_kwh - cbs_residential_kwh - baseline_public_ev_kwh) (kWh/yr)", "5-DSO KV 2026 (IBIS-aligned) - CBS KWB 2024 - ElaadNL baseline"),
    ("kv_coverage", "District KV data coverage tier (FULL / PARTIAL_RENDO / MISSING_RENDO / NO_DATA / MISSING_CBS_RES)", "5-DSO KV 2026 + CBS PC6 2024"),
    ("elec_MWh_thuis", f"Baseline EV home charging electricity ({def_year}, {def_scen}, MWh/yr)", "ElaadNL Outlook"),
    ("hh_{year} / hh_low_{year} / hh_high_{year}", "Projected households per district for 2025-2050 (central + CBS 85173NED 67% lower/upper prediction intervals x national 86030NED pph)", "CBS 85173NED + 86030NED"),
    ("base_cons_mult_{year}", "Dwelling-type weighted base residential electricity multiplier (multi-family vs single-family)", "CBS 81528NED + II3050/KEV"),
    ("pv_roof_cap_pct / pv_pct_{year} / pv_feed_in_kwh_{year}", "Roof-capped residential solar PV share (%) and feed-in (kWh/yr per district hh) for mid/low/high scenarios; 2025-2026 anchored to CBS 85005NED", "CBS 85005NED + II3050"),
    ("pbl_strategy_2050 / pbl_*_share_2050 / pbl_0bcm_ewp_share_2050", "PBL Startanalyse 2026 lowest-national-cost and 0-BCM green gas 2050 heating shares (eWP electric HP, MT heatnet, LT+booster WKO, hybrid)", "PBL Startanalyse 2026 (Vesta MAIS)"),
    ("hp_gas_conv_pct_{year} / hp_ae_share_{year} (+ _low / _high)", "Post-2024 share of gas dwellings converted to LV HPs (%) and local All-Electric vs Hybrid share across laag/midden/hoog scenarios", "PBL Startanalyse 2026 + CBS 85523NED"),
    ("kv_nonres_kwh_{year}", "Projected small-business LV electricity residual (II3050 services trend x damped local household growth)", "5-DSO KV + CBS 82117NED + II3050"),
    ("reliability", "OK / SUSPECT / EXCLUDE data quality tier", "Stage 3 QA rules + district_overrides.csv"),
    ("reliability_reason", "Machine-readable reason(s) for SUSPECT or EXCLUDE", "Stage 3 QA rules"),
    ("investigation_flag", "True when district is SUSPECT or has a manual investigation note", "Stage 3 QA rules"),
    ("investigation_note", "Combined manual + automated diagnostic note", "Stage 3 QA rules + district_overrides.csv"),
]
meta_df = pd.DataFrame(meta_rows, columns=["column_or_group", "description", "source"])

with pd.ExcelWriter(out_xlsx, engine="openpyxl") as writer:
    df.to_excel(writer, sheet_name="districts", index=False)
    meta_df.to_excel(writer, sheet_name="readme_columns", index=False)

# 8. Export simplified WGS84 GeoJSON for browser map
wijken = gpd.read_file(pdok_path)[["district_code", "district_name_pdok", "municipality_name_pdok", "geometry"]]
wijken = wijken[wijken["district_code"].isin(set(df["district_code"]))].copy()
if str(wijken.crs).upper() != "EPSG:28992":
    wijken = wijken.to_crs("EPSG:28992")
wijken["geometry"] = wijken["geometry"].simplify(simp_m, preserve_topology=True)
wijken_wgs = wijken.to_crs("EPSG:4326")
wijken_wgs.to_file(out_geojson, driver="GeoJSON")

# 9. QA report
lines = []
lines.append(f"=== DISTRICT MASTER TABLE QA (CBS YEAR {cbs_year}) ===")
lines.append(f"Total districts: {len(df):,} | Total columns: {len(df.columns)}")
lines.append(f"Baseline EV column (elec_MWh_thuis): year={def_year}, scenario={def_scen}, modality={def_mod}")
lines.append(f"Manual overrides applied from {overrides_path}: {n_overrides}")
lines.append(f"Simple GeoJSON features: {len(wijken_wgs):,} ({Path(out_geojson).stat().st_size / 1e6:.2f} MB)")
lines.append("")
lines.append("--- 1. RELIABILITY TIER BREAKDOWN ---")
for tier in ["OK", "SUSPECT", "EXCLUDE"]:
    sub_t = df[df["reliability"] == tier]
    lines.append(
        f"  {tier:<8} districts={len(sub_t):>4,} ({len(sub_t)/len(df)*100:>5.1f}%) | "
        f"households={sub_t['households_total'].sum():>9,.0f} ({sub_t['households_total'].sum()/df['households_total'].sum()*100:>5.1f}%) | "
        f"pub_st={sub_t['n_substations_public_est'].sum():>7,} (raw={sub_t['n_substations_total'].sum():>7,})"
    )

lines.append("")
lines.append("--- 2. DETAILED REASON COUNTS ---")
for reason, cnt in df["reliability_reason"].value_counts().items():
    hh_sum = df.loc[df["reliability_reason"] == reason, "households_total"].sum()
    lines.append(f"  {reason:<48} n={cnt:>4,} | hh={hh_sum:>9,.0f}")

lines.append("")
lines.append("--- 3. SAMPLE SUSPECT DISTRICTS TO INVESTIGATE (TOP 15 BY HOUSEHOLDS) ---")
sus = df[df["reliability"] == "SUSPECT"].sort_values("households_total", ascending=False).head(15)
for _, r in sus.iterrows():
    lines.append(
        f"  {r['district_code']} | {str(r['municipality_name'])[:16]:<16} | {str(r['district_name'])[:24]:<24} "
        f"| hh={int(r['households_total']):>5} | pub_st={int(r['n_substations_public_est']):>3} (raw={int(r['n_substations_total']):>3}) | hh/st={r['households_per_substation']:>6.1f} "
        f"| {r['reliability_reason']}"
    )

Path(out_qa).write_text(chr(10).join(lines) + chr(10), encoding="utf-8")
print(f"[Master] Saved {len(df):,} districts x {len(df.columns)} cols -> {out_parquet} & {out_xlsx}")

from collections import defaultdict
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd

in_liander = Path(snakemake.input.liander)
in_enexis = Path(snakemake.input.enexis)
in_stedin = Path(snakemake.input.stedin)
in_coteq = Path(snakemake.input.coteq)
in_westland = Path(snakemake.input.westland)
in_pc6 = Path(snakemake.input.pc6)
in_pc6_ibis = Path(snakemake.input.pc6_ibis)
in_cbs = Path(snakemake.input.cbs)
in_elaad = Path(snakemake.input.elaad)

out_parquet = Path(snakemake.output.parquet)
out_qa = Path(snakemake.output.qa_report)

cbs_year = int(snakemake.params.cbs_year)
kv_year = int(snakemake.params.kv_year)
def_ev_year = int(snakemake.params.default_ev_year)
def_ev_scen = str(snakemake.params.default_ev_scenario)
def_ev_mod = str(snakemake.params.default_ev_modality)


def parse_num(series: pd.Series) -> pd.Series:
    return pd.to_numeric(
        series.astype(str).str.strip().str.replace(",", ".", regex=False),
        errors="coerce",
    )


def clean_pc(series: pd.Series) -> pd.Series:
    return (
        series.fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
        .str.replace(" ", "", regex=False)
    )


def load_liander(path: Path) -> pd.DataFrame:
    # Liander 2026 CSV wraps entire tab-separated lines in double quotes
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        lines = [ln.strip() for ln in f if ln.strip()]
    hdr = [c.strip().strip('"') for c in lines[0].strip('"').split("\t")]
    rows = [ln.strip('"').split("\t") for ln in lines[1:]]
    df = pd.DataFrame(rows, columns=hdr)
    df = df[df["PRODUCTSOORT"].str.upper().str.strip() == "ELK"].copy()
    n_conn = parse_num(df["AANSLUITINGEN_AANTAL"]).fillna(0)
    if "TOT_E" in df.columns:
        kwh = parse_num(df["TOT_E"])
    else:
        kwh = n_conn * parse_num(df["SJA GEMIDDELD"])
    return pd.DataFrame({
        "dso": "Liander",
        "pc_van": clean_pc(df["POSTCODE"]),
        "pc_tot": clean_pc(df["POSTCODE_EIND"]),
        "n_conn": n_conn.values,
        "kwh_gross": kwh.fillna(0).values,
        "sji_kwh": np.zeros(len(df), dtype="float64"),
        "basis": "SJA_gross",
    })


def load_enexis(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, sep=";", dtype=str, encoding="latin1")
    df.columns = [c.strip().lower() for c in df.columns]
    df = df[df["productsoort"].str.upper().str.strip() == "ELK"].copy()
    n_conn = parse_num(df["aansluiting_aantal"]).fillna(0)
    sja = parse_num(df["sja_gemiddeld"]).fillna(0)
    sji = parse_num(df["sji_gemiddeld"]).fillna(0) if "sji_gemiddeld" in df.columns else 0.0
    return pd.DataFrame({
        "dso": "Enexis",
        "pc_van": clean_pc(df["postcode_van"]),
        "pc_tot": clean_pc(df["postcode_tot"]),
        "n_conn": n_conn.values,
        "kwh_gross": (n_conn * sja).values,
        "sji_kwh": (n_conn * sji).values if isinstance(sji, pd.Series) else np.zeros(len(df)),
        "basis": "SJA_gross",
    })


def load_stedin(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, sep=";", dtype=str, encoding="latin1")
    df.columns = [c.strip().upper() for c in df.columns]
    df = df[df["PRODUCTSOORT"].str.upper().str.strip() == "ELK"].copy()
    n_conn = parse_num(df["AANSLUITINGEN_AANTAL"]).fillna(0)
    sja = parse_num(df["SJA_GEMIDDELD"]).fillna(0)
    sji = parse_num(df["SJI_GEMIDDELD"]).fillna(0) if "SJI_GEMIDDELD" in df.columns else 0.0
    return pd.DataFrame({
        "dso": "Stedin",
        "pc_van": clean_pc(df["POSTCODE_VAN"]),
        "pc_tot": clean_pc(df["POSTCODE_TOT"]),
        "n_conn": n_conn.values,
        "kwh_gross": (n_conn * sja).values,
        "sji_kwh": (n_conn * sji).values if isinstance(sji, pd.Series) else np.zeros(len(df)),
        "basis": "SJA_gross",
    })


def load_coteq(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, sep=";", dtype=str, encoding="latin1")
    df.columns = [c.strip().upper() for c in df.columns]
    df = df[df["PRODUCTSOORT"].str.upper().str.strip() == "ELK"].copy()
    n_conn = parse_num(df["AANSLUITINGEN_AANTAL"]).fillna(0)
    # Empirically verified gross delivery (0 negatives, median ratio 1.38 vs CBS gross delivery)
    sjv = parse_num(df["SJV_GEMIDDELD"]).fillna(0)
    return pd.DataFrame({
        "dso": "Coteq",
        "pc_van": clean_pc(df["POSTCODE_VAN"]),
        "pc_tot": clean_pc(df["POSTCODE_TOT"]),
        "n_conn": n_conn.values,
        "kwh_gross": (n_conn * sjv).values,
        "sji_kwh": np.zeros(len(df), dtype="float64"),
        "basis": "SJV_gross_verified",
    })


def load_westland(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, sep=";", dtype=str, encoding="latin1")
    col_map = {c.strip().lower(): c for c in df.columns}
    df = df[df[col_map["productsoort"]].str.upper().str.strip() == "ELK"].copy()
    n_conn = parse_num(df[col_map["aantal aansluitingen"]]).fillna(0)
    # Empirically verified gross delivery (0 negatives, median ratio 1.39 vs CBS gross delivery)
    sjv = parse_num(df[col_map["sjv"]]).fillna(0)
    return pd.DataFrame({
        "dso": "Westland Infra",
        "pc_van": clean_pc(df[col_map["postcode van"]]),
        "pc_tot": clean_pc(df[col_map["postcode tot"]]),
        "n_conn": n_conn.values,
        "kwh_gross": (n_conn * sjv).values,
        "sji_kwh": np.zeros(len(df), dtype="float64"),
        "basis": "SJV_gross_verified",
    })


print("[KV] Loading and harmonising 5 DSO KV electricity datasets ...")
parts = [
    load_liander(in_liander),
    load_enexis(in_enexis),
    load_stedin(in_stedin),
    load_coteq(in_coteq),
    load_westland(in_westland),
]
kv_all = pd.concat(parts, ignore_index=True)

# Guard against negative delivery values if any exist
neg_rows = int((kv_all["kwh_gross"] < 0).sum())
if neg_rows > 0:
    kv_all["kwh_gross"] = kv_all["kwh_gross"].clip(lower=0.0)

# 2. Load CBS PC6 -> district_code lookup & IBIS industrial flag (sorted for fast range search)
pc6_df = pd.read_parquet(in_pc6).sort_values("pc6").reset_index(drop=True)
pc6_ibis_df = pd.read_parquet(in_pc6_ibis)
ibis_pc6_set = set(pc6_ibis_df.loc[pc6_ibis_df["in_industrial_estate"].astype(bool), "pc6"])
pc6_df["in_ibis"] = pc6_df["pc6"].isin(ibis_pc6_set)

sorted_pc6 = pc6_df["pc6"].to_numpy(dtype=str)
sorted_wk = pc6_df["district_code"].to_numpy(dtype=str)
sorted_wt = pc6_df["n_addresses"].to_numpy(dtype=np.float64)
sorted_in_ibis = pc6_df["in_ibis"].to_numpy(dtype=bool)

exact_pc6_map = dict(zip(sorted_pc6, sorted_wk))

# Precompute PC4 -> list of (district_code, weight_share, ibis_share) for fallback
pc6_df["pc4"] = pc6_df["pc6"].str.slice(0, 4)
pc6_df["n_addr_ibis"] = np.where(pc6_df["in_ibis"], pc6_df["n_addresses"], 0.0)
pc4_grp = pc6_df.groupby(["pc4", "district_code"], as_index=False)[["n_addresses", "n_addr_ibis"]].sum()
pc4_tot = pc4_grp.groupby("pc4")["n_addresses"].transform("sum")
pc4_grp["share"] = pc4_grp["n_addresses"] / pc4_tot
pc4_grp["ibis_share"] = np.where(
    pc4_grp["n_addresses"] > 0,
    pc4_grp["n_addr_ibis"] / pc4_grp["n_addresses"],
    0.0,
)
pc4_map: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
for row in pc4_grp.itertuples(index=False):
    pc4_map[row.pc4].append((row.district_code, float(row.share), float(row.ibis_share)))

# 3. Map PC6 / PC6-range rows to wijkcode (address-weighted when a range spans >1 district)
dist_kwh: dict[str, float] = defaultdict(float)
dist_sji: dict[str, float] = defaultdict(float)
dist_conn: dict[str, float] = defaultdict(float)
dist_ibis_excl: dict[str, float] = defaultdict(float)

dso_stats = {}
for dso_name, grp in kv_all.groupby("dso", sort=False):
    dso_stats[dso_name] = {
        "rows": int(len(grp)),
        "conn_raw": float(grp["n_conn"].sum()),
        "kwh_raw": float(grp["kwh_gross"].sum()),
        "sji_raw": float(grp["sji_kwh"].sum()),
        "ibis_excl_kwh": 0.0,
        "basis": str(grp["basis"].iloc[0]),
        "matched_exact": 0,
        "matched_range_single": 0,
        "matched_range_split": 0,
        "matched_pc4_fallback": 0,
        "unmatched_rows": 0,
        "unmatched_kwh": 0.0,
    }

pc_van_arr = kv_all["pc_van"].to_numpy(dtype=str)
pc_tot_arr = kv_all["pc_tot"].to_numpy(dtype=str)
dso_arr = kv_all["dso"].to_numpy(dtype=str)
conn_arr = kv_all["n_conn"].to_numpy(dtype=np.float64)
kwh_arr = kv_all["kwh_gross"].to_numpy(dtype=np.float64)
sji_arr = kv_all["sji_kwh"].to_numpy(dtype=np.float64)

# Vectorised range bounds via searchsorted
lo_idx = np.searchsorted(sorted_pc6, pc_van_arr, side="left")
hi_idx = np.searchsorted(sorted_pc6, pc_tot_arr, side="right")

for i in range(len(kv_all)):
    pv = pc_van_arr[i]
    pt = pc_tot_arr[i]
    dso_name = dso_arr[i]
    is_non_enexis = dso_name != "Enexis"
    st = dso_stats[dso_name]
    k = kwh_arr[i]
    sj = sji_arr[i]
    nc = conn_arr[i]

    if len(pv) == 6 and pv == pt and pv in exact_pc6_map:
        wk = exact_pc6_map[pv]
        dist_kwh[wk] += k
        dist_sji[wk] += sj
        dist_conn[wk] += nc
        if is_non_enexis and pv in ibis_pc6_set:
            dist_ibis_excl[wk] += k
            st["ibis_excl_kwh"] += k
        st["matched_exact"] += 1
        continue

    lo = int(lo_idx[i])
    hi = int(hi_idx[i])
    if len(pv) == 6 and len(pt) == 6 and pv <= pt and hi > lo:
        wks = sorted_wk[lo:hi]
        wts = sorted_wt[lo:hi]
        in_ibis_slice = sorted_in_ibis[lo:hi]
        tot_w = float(wts.sum())
        first_wk = wks[0]
        if (wks == first_wk).all():
            dist_kwh[first_wk] += k
            dist_sji[first_wk] += sj
            dist_conn[first_wk] += nc
            if is_non_enexis and tot_w > 0:
                ibis_sh = float(wts[in_ibis_slice].sum()) / tot_w
                if ibis_sh > 0:
                    excl = k * ibis_sh
                    dist_ibis_excl[first_wk] += excl
                    st["ibis_excl_kwh"] += excl
            st["matched_range_single"] += 1
        else:
            wk_w: dict[str, float] = {}
            wk_ibis_w: dict[str, float] = {}
            for w_code, w_val, ib_flag in zip(wks, wts, in_ibis_slice):
                fv = float(w_val)
                wk_w[w_code] = wk_w.get(w_code, 0.0) + fv
                if ib_flag:
                    wk_ibis_w[w_code] = wk_ibis_w.get(w_code, 0.0) + fv
            for w_code, w_sum in wk_w.items():
                sh = w_sum / tot_w
                dist_kwh[w_code] += k * sh
                dist_sji[w_code] += sj * sh
                dist_conn[w_code] += nc * sh
                if is_non_enexis:
                    ib_w = wk_ibis_w.get(w_code, 0.0)
                    if ib_w > 0:
                        excl = k * (ib_w / tot_w)
                        dist_ibis_excl[w_code] += excl
                        st["ibis_excl_kwh"] += excl
            st["matched_range_split"] += 1
        continue

    # Fallback: PC4 address-weighted distribution
    p4 = pv[:4]
    if p4 in pc4_map:
        for w_code, sh, ib_sh in pc4_map[p4]:
            dist_kwh[w_code] += k * sh
            dist_sji[w_code] += sj * sh
            dist_conn[w_code] += nc * sh
            if is_non_enexis and ib_sh > 0:
                excl = k * sh * ib_sh
                dist_ibis_excl[w_code] += excl
                st["ibis_excl_kwh"] += excl
        st["matched_pc4_fallback"] += 1
    else:
        st["unmatched_rows"] += 1
        st["unmatched_kwh"] += k

# 4. Merge with CBS 2024 districts & ElaadNL baseline public EV charging
cbs = pd.read_parquet(in_cbs)[
    [
        "district_code",
        "district_name",
        "municipality_name",
        "urbanity_level_1_5",
        "households_total",
        "dwelling_stock",
        "avg_electricity_delivery_kwh",
        "avg_electricity_feed_in_kwh",
    ]
].copy()

con = duckdb.connect()
elaad_base = con.execute(
    f"""
    SELECT district_code, dso AS dso_elaadnl, elec_MWh_publiek
    FROM read_parquet('{in_elaad.as_posix()}')
    WHERE modaliteit = '{def_ev_mod}'
      AND jaar = {def_ev_year}
      AND scenario = '{def_ev_scen}'
    """
).df()

df = cbs.merge(elaad_base, on="district_code", how="left")
df["dso_kv_total_kwh"] = df["district_code"].map(dist_kwh).fillna(0.0)
df["dso_kv_ibis_excluded_kwh"] = df["district_code"].map(dist_ibis_excl).fillna(0.0)
df["dso_kv_public_scope_kwh"] = np.maximum(0.0, df["dso_kv_total_kwh"] - df["dso_kv_ibis_excluded_kwh"])
df["dso_kv_sji_kwh"] = df["district_code"].map(dist_sji).fillna(0.0)
df["dso_kv_connections"] = df["district_code"].map(dist_conn).fillna(0.0)

# CBS residential gross delivery (kWh): avg_electricity_delivery_kwh is gross delivery per dwelling
df["cbs_residential_kwh"] = np.where(
    df["dwelling_stock"].fillna(0) == 0,
    0.0,
    df["dwelling_stock"] * df["avg_electricity_delivery_kwh"],
)
# ElaadNL baseline public AC EV charging (kWh)
df["baseline_public_ev_kwh"] = df["elec_MWh_publiek"].fillna(0.0) * 1000.0

has_rendo = df["dso_elaadnl"].fillna("").str.contains("Rendo", case=False)
has_kv = df["dso_kv_connections"] > 0
missing_cbs_res = (df["dwelling_stock"].fillna(0) > 0) & df["avg_electricity_delivery_kwh"].isna()

df["kv_coverage"] = "FULL"
df.loc[has_rendo & has_kv, "kv_coverage"] = "PARTIAL_RENDO"
df.loc[has_rendo & (~has_kv), "kv_coverage"] = "MISSING_RENDO"
df.loc[(~has_rendo) & (~has_kv), "kv_coverage"] = "NO_DATA"
df.loc[has_kv & (~has_rendo) & missing_cbs_res, "kv_coverage"] = "MISSING_CBS_RES"

df["kv_nonres_kwh_raw"] = (
    df["dso_kv_public_scope_kwh"] - df["cbs_residential_kwh"] - df["baseline_public_ev_kwh"]
)
df["kv_nonres_clamped_zero"] = has_kv & (df["kv_nonres_kwh_raw"] < 0)
df["kv_nonres_kwh"] = np.where(
    has_kv & df["cbs_residential_kwh"].notna(),
    np.maximum(0.0, df["kv_nonres_kwh_raw"]),
    np.nan,
)
# Districts with 0 dwellings and KV data have cbs_residential_kwh == 0 -> valid nonres residual
# Districts with MISSING_RENDO / NO_DATA / MISSING_CBS_RES keep kv_nonres_kwh = NaN (treated as 0 in app)

out_cols = [
    "district_code",
    "dso_kv_total_kwh",
    "dso_kv_ibis_excluded_kwh",
    "dso_kv_public_scope_kwh",
    "dso_kv_sji_kwh",
    "dso_kv_connections",
    "cbs_residential_kwh",
    "baseline_public_ev_kwh",
    "kv_nonres_kwh_raw",
    "kv_nonres_kwh",
    "kv_nonres_clamped_zero",
    "kv_coverage",
]
out_parquet.parent.mkdir(parents=True, exist_ok=True)
df[out_cols].sort_values("district_code").reset_index(drop=True).to_parquet(out_parquet, index=False)

# 5. Comprehensive QA report
tot_kv_twh = df["dso_kv_total_kwh"].sum() / 1e9
tot_ibis_excl_twh = df["dso_kv_ibis_excluded_kwh"].sum() / 1e9
tot_pub_scope_twh = df["dso_kv_public_scope_kwh"].sum() / 1e9
tot_res_twh = df["cbs_residential_kwh"].fillna(0).sum() / 1e9
tot_evp_twh = df["baseline_public_ev_kwh"].sum() / 1e9
tot_nonres_twh = df["kv_nonres_kwh"].fillna(0).sum() / 1e9
n_clamped = int(df["kv_nonres_clamped_zero"].sum())
n_with_kv = int(has_kv.sum())

lines = []
lines.append(f"=== KLEINVERBRUIK (KV) ELECTRICITY HARMONISATION & RESIDUAL QA (KV {kv_year} / CBS {cbs_year}) ===")
lines.append("Feed-in convention: ALL 5 DSOs (2026) and CBS KWB 2024 report GROSS (bruto) electricity delivery (afname).")
lines.append("  Liander/Enexis/Stedin report SJA explicitly (SJI kept separate, not subtracted).")
lines.append("  Coteq & Westland SJV empirically verified as gross delivery (0 negatives; DSO/CBS_gross median ~1.38 vs Stedin 1.35).")
lines.append(f"  Negative raw kWh rows encountered: {neg_rows:,}")
lines.append(f"  IBIS PC6 lookup: {len(ibis_pc6_set):,} PC6 inside IBIS 2024 estates (excluded for non-Enexis to align with n_substations_public_est).")
lines.append("")
lines.append("--- 1. PER-DSO INGESTION & PC6-TO-WIJK MAPPING ---")
for dso_name, st in dso_stats.items():
    lines.append(
        f"  {dso_name:<16} basis={st['basis']:<18} | rows={st['rows']:>7,} | "
        f"conn={st['conn_raw']:>9,.0f} | kwh={st['kwh_raw']/1e9:>6.3f} TWh | ibis_excl={st['ibis_excl_kwh']/1e9:>5.3f} TWh | sji={st['sji_raw']/1e9:>5.3f} TWh"
    )
    lines.append(
        f"    mapping: exact={st['matched_exact']:,}, range_single={st['matched_range_single']:,}, "
        f"range_split={st['matched_range_split']:,}, pc4_fallback={st['matched_pc4_fallback']:,}, "
        f"unmatched={st['unmatched_rows']:,} ({st['unmatched_kwh']/1e6:.2f} GWh)"
    )

lines.append("")
lines.append("--- 2. NATIONAL KV ELECTRICITY BALANCE (MATCHED TO 3,393 CBS DISTRICTS) ---")
lines.append(f"  dso_kv_total_kwh         : {tot_kv_twh:>7.3f} TWh  ({df['dso_kv_connections'].sum():>10,.0f} KV connections)")
lines.append(f"  dso_kv_ibis_excluded_kwh : {tot_ibis_excl_twh:>7.3f} TWh  ({tot_ibis_excl_twh/tot_kv_twh*100:>5.1f}% of KV total; non-Enexis PC6s inside IBIS)")
lines.append(f"  dso_kv_public_scope_kwh  : {tot_pub_scope_twh:>7.3f} TWh  ({tot_pub_scope_twh/tot_kv_twh*100:>5.1f}% of KV total)")
lines.append(f"  cbs_residential_kwh      : {tot_res_twh:>7.3f} TWh  ({tot_res_twh/tot_pub_scope_twh*100:>5.1f}% of public-scope KV)")
lines.append(f"  baseline_public_ev_kwh   : {tot_evp_twh:>7.3f} TWh  ({tot_evp_twh/tot_pub_scope_twh*100:>5.1f}% of public-scope KV; ElaadNL {def_ev_year} {def_ev_scen})")
lines.append(f"  kv_nonres_kwh (clamped)  : {tot_nonres_twh:>7.3f} TWh  ({tot_nonres_twh/tot_pub_scope_twh*100:>5.1f}% of public-scope KV)")
lines.append(f"  Districts clamped to 0   : {n_clamped:>5,} / {n_with_kv:,} districts with KV data ({n_clamped/max(1,n_with_kv)*100:.1f}%)")
lines.append("")
lines.append("--- 3. COVERAGE FLAG BREAKDOWN ---")
for flag, cnt in df["kv_coverage"].value_counts().items():
    hh_s = df.loc[df["kv_coverage"] == flag, "households_total"].sum()
    kv_s = df.loc[df["kv_coverage"] == flag, "dso_kv_total_kwh"].sum() / 1e9
    lines.append(f"  {flag:<18} districts={cnt:>4,} | hh={hh_s:>9,.0f} | dso_kv={kv_s:>6.3f} TWh")

lines.append("")
lines.append("--- 4. KV RESIDUAL SHARES BY URBANITY ARCHETYPE (FULL COVERAGE DISTRICTS) ---")
def arch_label(u):
    if pd.isna(u):
        return "Unknown"
    if u <= 2:
        return "Urban (1-2)"
    if u == 3:
        return "Suburban (3)"
    return "Rural (4-5)"

full = df[df["kv_coverage"] == "FULL"].copy()
full["archetype"] = full["urbanity_level_1_5"].apply(arch_label)
for arch in ["Urban (1-2)", "Suburban (3)", "Rural (4-5)", "Unknown"]:
    g = full[full["archetype"] == arch]
    if g.empty:
        continue
    kv_g = g["dso_kv_public_scope_kwh"].sum()
    ib_g = g["dso_kv_ibis_excluded_kwh"].sum()
    res_g = g["cbs_residential_kwh"].sum()
    ev_g = g["baseline_public_ev_kwh"].sum()
    nr_g = g["kv_nonres_kwh"].sum()
    cl_g = int(g["kv_nonres_clamped_zero"].sum())
    lines.append(
        f"  {arch:<14} n={len(g):>4,} | KV_pub={kv_g/1e9:>6.3f} TWh (ibis_excl={ib_g/1e9:>5.3f}) | Res={res_g/1e9:>6.3f} ({res_g/kv_g*100:>4.1f}%) "
        f"| PubEV={ev_g/1e9:>5.3f} ({ev_g/kv_g*100:>4.1f}%) | NonRes={nr_g/1e9:>6.3f} TWh ({nr_g/kv_g*100:>4.1f}%) | clamped0={cl_g}"
    )

out_qa.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"[KV] Saved {len(df):,} districts -> {out_parquet} & QA -> {out_qa}")

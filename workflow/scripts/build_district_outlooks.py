import json
from pathlib import Path

import numpy as np
import pandas as pd


cbs_path = Path(snakemake.input.cbs)
kv_path = Path(snakemake.input.kv)
pbl_path = Path(snakemake.input.pbl)
muni_path = Path(snakemake.input.muni)
anchors_path = Path(snakemake.input.anchors)

out_parquet = Path(snakemake.output.parquet).resolve()
out_qa = Path(snakemake.output.qa_report).resolve()
out_parquet.parent.mkdir(parents=True, exist_ok=True)

years = [int(y) for y in snakemake.params.years]
lt_weight = float(snakemake.params.lt_weight)
traj = dict(snakemake.params.trajectories)

cbs = pd.read_parquet(cbs_path)
kv = pd.read_parquet(kv_path)
pbl = pd.read_parquet(pbl_path)
muni = pd.read_parquet(muni_path)
anchors = json.loads(anchors_path.read_text(encoding="utf-8"))

pph_map = {int(k): float(v) for k, v in anchors["pph_by_year"].items()}

# ---------------------------------------------------------------------------
# 1. Municipal Household & Solar PV Multipliers (2024 -> 2050)
# ---------------------------------------------------------------------------
nl_pop = muni[muni["region_code"] == "NL01"].set_index("year")["pop_mid"].to_dict()
gm_pop = muni[muni["region_code"].str.startswith("GM")].copy()
pop_mid_lut = gm_pop.pivot(index="region_code", columns="year", values="pop_mid")
pop_lo_lut = gm_pop.pivot(index="region_code", columns="year", values="pop_low")
pop_hi_lut = gm_pop.pivot(index="region_code", columns="year", values="pop_high")

nl_pv = muni[muni["region_code"] == "NL01"].set_index("year")[["pv_inst", "pv_kwp"]].to_dict("index")
gm_pv = muni[muni["region_code"].str.startswith("GM")].copy()
pv_inst_lut = gm_pv.pivot(index="region_code", columns="year", values="pv_inst")
pv_kwp_lut = gm_pv.pivot(index="region_code", columns="year", values="pv_kwp")

base_df = cbs[["district_code", "municipality_code", "urbanity_level_1_5", "households_total",
               "pct_single_family_homes", "pct_multi_family_homes", "avg_electricity_delivery_kwh",
               "avg_electricity_feed_in_kwh", "dwellings_with_solar_pv",
               "dwellings_mainly_electric_heating", "avg_natural_gas_m3",
               "dwellings_natural_gas_pct", "dwellings_district_heating_pct"]].merge(
    kv[["district_code", "kv_nonres_kwh"]], on="district_code", how="left"
)
assert len(base_df) == len(cbs), "KV merge altered district count"

out = pd.DataFrame({"district_code": base_df["district_code"]})
gms = base_df["municipality_code"].astype(str).str.strip()
hh_2024 = base_df["households_total"].fillna(0.0).to_numpy(dtype=float)

n_gm_matched = gms.isin(pop_mid_lut.index).sum()
n_unique_gm_matched = gms[gms.isin(pop_mid_lut.index)].nunique()
n_unique_gm_tot = gms.nunique()

def muni_pop_ratio(lut: pd.DataFrame, y: int) -> np.ndarray:
    nl_r = nl_pop[y] / nl_pop[2024]
    out_r = np.full(len(gms), nl_r, dtype=float)
    if 2024 in lut.columns and y in lut.columns:
        s24 = gms.map(lut[2024]).to_numpy(dtype=float)
        sy = gms.map(lut[y]).to_numpy(dtype=float)
        ok = np.isfinite(s24) & (s24 > 0) & np.isfinite(sy) & (sy > 0)
        out_r[ok] = sy[ok] / s24[ok]
    return out_r

hh_mult_mid = {}
hh_proj = {}
hh_proj_low = {}
hh_proj_high = {}
for y in years:
    pph_scale = pph_map[2024] / pph_map[y]
    for tag, lut, col_pfx in [("mid", pop_mid_lut, "hh"), ("low", pop_lo_lut, "hh_low"), ("high", pop_hi_lut, "hh_high")]:
        pr = muni_pop_ratio(lut, y)
        hm = pr * pph_scale
        vals = np.where(hh_2024 > 0, np.round(hh_2024 * hm), 0.0)
        if tag == "mid":
            hh_mult_mid[y] = hm
            hh_proj[y] = vals
        elif tag == "low":
            hh_proj_low[y] = vals
        else:
            hh_proj_high[y] = vals
        out[f"{col_pfx}_{y}"] = vals

# ---------------------------------------------------------------------------
# 2. Urban / Dwelling-Type Base Household Electricity Multiplier
# ---------------------------------------------------------------------------
sf_raw = base_df["pct_single_family_homes"].to_numpy(dtype=float)
mf_raw = base_df["pct_multi_family_homes"].to_numpy(dtype=float)
urb = base_df["urbanity_level_1_5"].to_numpy(dtype=float)

# Fallback multi-family shares by CBS urbanity level (1=very urban .. 5=rural)
urb_mf_fallback = {1.0: 0.72, 2.0: 0.42, 3.0: 0.22, 4.0: 0.12, 5.0: 0.06}
s_mf = np.empty(len(base_df), dtype=float)
for i in range(len(base_df)):
    sf, mf = sf_raw[i], mf_raw[i]
    if np.isfinite(sf) and np.isfinite(mf) and (sf + mf) > 0:
        s_mf[i] = np.clip(mf / (sf + mf), 0.0, 1.0)
    elif np.isfinite(mf):
        s_mf[i] = np.clip(mf / 100.0, 0.0, 1.0)
    else:
        s_mf[i] = urb_mf_fallback.get(urb[i], 0.25)
s_sf = 1.0 - s_mf

mf_mult = {int(k): float(v) for k, v in traj["base_elec_mult_multi_family"].items()}
sf_mult = {int(k): float(v) for k, v in traj["base_elec_mult_single_family"].items()}
for y in years:
    out[f"base_cons_mult_{y}"] = np.round(s_mf * mf_mult[y] + s_sf * sf_mult[y], 4)

# ---------------------------------------------------------------------------
# 3. Rooftop Solar PV Outlook (CBS 85005NED for 2025-2026 + Capped S-Curve to 2050)
# ---------------------------------------------------------------------------
F_2024 = np.where(np.isfinite(base_df["avg_electricity_feed_in_kwh"]), base_df["avg_electricity_feed_in_kwh"], 0.0)
p_raw_2024 = base_df["dwellings_with_solar_pv"].to_numpy(dtype=float) / 100.0
p_2024 = np.where(np.isfinite(p_raw_2024), np.clip(p_raw_2024, 0.0, 0.97), np.clip(F_2024 / 2700.0, 0.0, 0.90))
# Per-PV-dwelling annual feed-in (kWh/yr per PV home)
f_pv_intensity = np.where((p_2024 >= 0.03) & (F_2024 > 0), np.clip(F_2024 / p_2024, 1200.0, 6000.0), 2700.0)

pv_kwp_per_inst = {int(k): float(v) for k, v in traj["pv_avg_kwp_per_inst"].items()}
pv_kwp_low = {int(k): float(v) for k, v in traj["pv_avg_kwp_per_inst_low"].items()}
pv_kwp_high = {int(k): float(v) for k, v in traj["pv_avg_kwp_per_inst_high"].items()}
pv_gwp_target = {int(k): float(v) for k, v in traj["pv_residential_gwp"].items()}
pv_gwp_low = {int(k): float(v) for k, v in traj["pv_residential_gwp_low"].items()}
pv_gwp_high = {int(k): float(v) for k, v in traj["pv_residential_gwp_high"].items()}
cap_sf = float(traj["pv_roof_cap_single_family"])
cap_mf = float(traj["pv_roof_cap_multi_family"])
cap_sf_hi = float(traj["pv_roof_cap_single_family_high"])
cap_mf_hi = float(traj["pv_roof_cap_multi_family_high"])

def muni_pv_ratio(lut: pd.DataFrame, col_nl_key: str, y: int) -> np.ndarray:
    nl_r = nl_pv[y][col_nl_key] / nl_pv[2024][col_nl_key]
    out_r = np.full(len(gms), nl_r, dtype=float)
    if 2024 in lut.columns and y in lut.columns:
        s24 = gms.map(lut[2024]).to_numpy(dtype=float)
        sy = gms.map(lut[y]).to_numpy(dtype=float)
        ok = np.isfinite(s24) & (s24 > 20) & np.isfinite(sy) & (sy > 20)
        # Guard extreme municipal reporting outliers
        ratio = np.where(ok, sy / np.where(ok, s24, 1.0), nl_r)
        ok = ok & (ratio > 0.70) & (ratio < 1.50)
        out_r[ok] = ratio[ok]
    return out_r

pv_share = {}
for y in [2025, 2026]:
    r_inst = muni_pv_ratio(pv_inst_lut, "pv_inst", y)
    r_kwp = muni_pv_ratio(pv_kwp_lut, "pv_kwp", y)
    # Per-household share grows by installations growth divided by household growth
    p_y = np.clip(p_2024 * (r_inst / np.maximum(0.85, hh_mult_mid[y])), 0.0, 0.97)
    pv_share[y] = p_y
    out[f"pv_pct_{y}"] = np.round(p_y * 100.0, 2)
    out[f"pv_pct_low_{y}"] = out[f"pv_pct_{y}"]
    out[f"pv_pct_high_{y}"] = out[f"pv_pct_{y}"]
    f_y = np.where(hh_2024 > 0, F_2024 * (r_kwp / np.maximum(0.85, hh_mult_mid[y])), 0.0)
    out[f"pv_feed_in_kwh_{y}"] = np.round(np.maximum(0.0, f_y), 1)
    out[f"pv_feed_in_kwh_low_{y}"] = out[f"pv_feed_in_kwh_{y}"]
    out[f"pv_feed_in_kwh_high_{y}"] = out[f"pv_feed_in_kwh_{y}"]

p_2026 = pv_share[2026]
# Physical roof suitability ceiling: never below current 2026 penetration (+3% minor headroom)
p_roof_max = np.maximum(np.minimum(0.97, p_2026 * 1.03), np.clip(cap_sf * s_sf + cap_mf * s_mf, 0.15, 0.95))
p_roof_max_high = np.maximum(p_roof_max, np.clip(cap_sf_hi * s_sf + cap_mf_hi * s_mf, 0.15, 0.96))
out["pv_roof_cap_pct"] = np.round(p_roof_max * 100.0, 1)


def solve_pv_year(hh_y: np.ndarray, p_cap: np.ndarray, target_gwp: float, kwp_inst: float) -> tuple[np.ndarray, np.ndarray]:
    """Solve uniform roof-headroom adoption factor to hit national GWp target."""
    headroom = np.maximum(0.0, p_cap - p_2026)
    target_kwp = target_gwp * 1e6
    base_kwp = np.sum(hh_y * p_2026) * kwp_inst
    max_kwp = np.sum(hh_y * p_cap) * kwp_inst
    if target_kwp <= base_kwp:
        gamma = 0.0
    elif target_kwp >= max_kwp:
        gamma = 1.0
    else:
        lo, hi = 0.0, 1.0
        for _ in range(45):
            mid = 0.5 * (lo + hi)
            g_kwp = np.sum(hh_y * (p_2026 + mid * headroom)) * kwp_inst
            if g_kwp < target_kwp:
                lo = mid
            else:
                hi = mid
        gamma = 0.5 * (lo + hi)
    p_y = np.clip(p_2026 + gamma * headroom, 0.0, 0.97)
    f_y = np.where(hh_y > 0, p_y * f_pv_intensity * (kwp_inst / pv_kwp_per_inst[2024]), 0.0)
    return p_y, np.maximum(0.0, f_y)


for y in [2030, 2035, 2040, 2045, 2050]:
    p_mid, f_mid = solve_pv_year(hh_proj[y], p_roof_max, pv_gwp_target[y], pv_kwp_per_inst[y])
    p_lo, f_lo = solve_pv_year(hh_proj_low[y], p_roof_max, pv_gwp_low[y], pv_kwp_low[y])
    p_hi, f_hi = solve_pv_year(hh_proj_high[y], p_roof_max_high, pv_gwp_high[y], pv_kwp_high[y])
    p_lo = np.minimum(p_lo, p_mid)
    p_hi = np.maximum(p_hi, p_mid)
    f_lo = np.minimum(f_lo, f_mid)
    f_hi = np.maximum(f_hi, f_mid)
    pv_share[y] = p_mid
    out[f"pv_pct_{y}"] = np.round(p_mid * 100.0, 2)
    out[f"pv_pct_low_{y}"] = np.round(p_lo * 100.0, 2)
    out[f"pv_pct_high_{y}"] = np.round(p_hi * 100.0, 2)
    out[f"pv_feed_in_kwh_{y}"] = np.round(f_mid, 1)
    out[f"pv_feed_in_kwh_low_{y}"] = np.round(f_lo, 1)
    out[f"pv_feed_in_kwh_high_{y}"] = np.round(f_hi, 1)

# ---------------------------------------------------------------------------
# 4. Heat Pump & Heating Mix Outlook (PBL Startanalyse 2026 LNK + 0BCM + CBS 85523NED)
# ---------------------------------------------------------------------------
pbl_cols = [
    "district_code", "pbl_strategy_2050",
    "pbl_ewp_share_2050", "pbl_mt_share_2050", "pbl_lt_share_2050", "pbl_hwp_share_2050",
    "pbl_0bcm_ewp_share_2050", "pbl_0bcm_mt_share_2050", "pbl_0bcm_lt_share_2050", "pbl_0bcm_hwp_share_2050",
    "pbl_dwellings",
]
df_hp = base_df.merge(pbl[pbl_cols], on="district_code", how="left")
n_pbl_direct = int(df_hp["pbl_ewp_share_2050"].notna().sum())

# Municipality fallback for districts lacking direct Startanalyse match
pbl_share_cols = [
    "pbl_ewp_share_2050", "pbl_mt_share_2050", "pbl_lt_share_2050", "pbl_hwp_share_2050",
    "pbl_0bcm_ewp_share_2050", "pbl_0bcm_mt_share_2050", "pbl_0bcm_lt_share_2050", "pbl_0bcm_hwp_share_2050",
]
pbl_valid = df_hp[df_hp["pbl_ewp_share_2050"].notna()].copy()
pbl_valid["_w"] = pbl_valid["pbl_dwellings"].fillna(1.0).clip(lower=1.0)
for col in pbl_share_cols:
    pbl_valid[f"_{col}"] = pbl_valid[col] * pbl_valid["_w"]
gm_pbl = pbl_valid.groupby("municipality_code").agg(
    **{"_w": ("_w", "sum"), "strat": ("pbl_strategy_2050", lambda s: s.mode().iloc[0] if len(s) else "mixed")},
    **{f"_sum_{col}": (f"_{col}", "sum") for col in pbl_share_cols},
)
for col in pbl_share_cols:
    gm_pbl[col] = gm_pbl[f"_sum_{col}"] / gm_pbl["_w"]

miss_pbl = df_hp["pbl_ewp_share_2050"].isna()
if miss_pbl.any():
    for col in pbl_share_cols:
        df_hp.loc[miss_pbl, col] = df_hp.loc[miss_pbl, "municipality_code"].map(gm_pbl[col])
    df_hp.loc[miss_pbl, "pbl_strategy_2050"] = df_hp.loc[miss_pbl, "municipality_code"].map(gm_pbl["strat"])

# National fallback if any district still missing
for col, val in [
    ("pbl_ewp_share_2050", 0.25), ("pbl_mt_share_2050", 0.15), ("pbl_lt_share_2050", 0.15), ("pbl_hwp_share_2050", 0.45),
    ("pbl_0bcm_ewp_share_2050", 0.62), ("pbl_0bcm_mt_share_2050", 0.28), ("pbl_0bcm_lt_share_2050", 0.10), ("pbl_0bcm_hwp_share_2050", 0.00),
]:
    df_hp[col] = df_hp[col].fillna(val)
df_hp["pbl_strategy_2050"] = df_hp["pbl_strategy_2050"].fillna("mixed")

out["pbl_strategy_2050"] = df_hp["pbl_strategy_2050"].astype(str)
out["pbl_ewp_share_2050"] = np.round(df_hp["pbl_ewp_share_2050"], 3)
out["pbl_mt_share_2050"] = np.round(df_hp["pbl_mt_share_2050"], 3)
out["pbl_lt_share_2050"] = np.round(df_hp["pbl_lt_share_2050"], 3)
out["pbl_hwp_share_2050"] = np.round(df_hp["pbl_hwp_share_2050"], 3)
out["pbl_0bcm_ewp_share_2050"] = np.round(df_hp["pbl_0bcm_ewp_share_2050"], 3)

s_ewp = df_hp["pbl_ewp_share_2050"].to_numpy(dtype=float)
s_lt = df_hp["pbl_lt_share_2050"].to_numpy(dtype=float)
s_hwp = df_hp["pbl_hwp_share_2050"].to_numpy(dtype=float)
s_ewp_0bcm = df_hp["pbl_0bcm_ewp_share_2050"].to_numpy(dtype=float)
s_lt_0bcm = df_hp["pbl_0bcm_lt_share_2050"].to_numpy(dtype=float)
s_hwp_0bcm = df_hp["pbl_0bcm_hwp_share_2050"].to_numpy(dtype=float)
e_2024 = np.where(np.isfinite(base_df["dwellings_mainly_electric_heating"]),
                  base_df["dwellings_mainly_electric_heating"].to_numpy(dtype=float) / 100.0, 0.08)
dh_2024 = np.where(np.isfinite(base_df["dwellings_district_heating_pct"]),
                   base_df["dwellings_district_heating_pct"].to_numpy(dtype=float) / 100.0, 0.04)
g_2024 = np.where(np.isfinite(base_df["dwellings_natural_gas_pct"]),
                  base_df["dwellings_natural_gas_pct"].to_numpy(dtype=float) / 100.0,
                  np.clip(1.0 - e_2024 - dh_2024, 0.05, 1.0))

# Post-2024 share of 2024 gas-boiler homes converting to electric/hybrid HPs (s1 eWP + s4 hWP + lt_weight * s3 booster)
hp_tot_target = s_ewp + s_hwp + lt_weight * s_lt
c_max = np.clip(np.maximum(0.0, hp_tot_target - 0.5 * e_2024) / np.maximum(0.08, g_2024), 0.05, 1.00)
hp_tot_0bcm = s_ewp_0bcm + s_hwp_0bcm + lt_weight * s_lt_0bcm
c_max_0bcm = np.clip(np.maximum(0.0, hp_tot_0bcm - 0.5 * e_2024) / np.maximum(0.08, g_2024), 0.05, 1.00)
c_max_high = np.maximum(c_max, c_max_0bcm)

# Local all-electric share from PBL LNK (mid/low) and 0-BCM (high)
pbl_ae_raw = (s_ewp + lt_weight * s_lt) / np.maximum(0.05, hp_tot_target)
pbl_ae_raw_0bcm = np.where(hp_tot_0bcm > 0.02, (s_ewp_0bcm + lt_weight * s_lt_0bcm) / np.maximum(0.02, hp_tot_0bcm), 1.0)
gas_m3 = np.where(np.isfinite(base_df["avg_natural_gas_m3"]), base_df["avg_natural_gas_m3"].to_numpy(dtype=float), 1050.0)
gas_penalty = np.clip((gas_m3 - 1150.0) / 800.0, -1.0, 1.0)

hp_prog = {int(k): float(v) for k, v in traj["hp_progress_of_2050_target"].items()}
hp_prog_low = {int(k): float(v) for k, v in traj["hp_progress_of_2050_target_low"].items()}
hp_prog_high = {int(k): float(v) for k, v in traj["hp_progress_of_2050_target_high"].items()}
hp_ae_base = {int(k): float(v) for k, v in traj["hp_all_electric_base_share"].items()}
hp_ae_base_low = {int(k): float(v) for k, v in traj["hp_all_electric_base_share_low"].items()}
hp_ae_base_high = {int(k): float(v) for k, v in traj["hp_all_electric_base_share_high"].items()}

for y in years:
    c_mid = np.round(100.0 * hp_prog[y] * c_max, 2)
    c_lo = np.minimum(c_mid, np.round(100.0 * hp_prog_low[y] * c_max, 2))
    c_hi = np.maximum(c_mid, np.round(100.0 * hp_prog_high[y] * c_max_high, 2))
    out[f"hp_gas_conv_pct_{y}"] = c_mid
    out[f"hp_gas_conv_pct_low_{y}"] = c_lo
    out[f"hp_gas_conv_pct_high_{y}"] = c_hi

    # Blend PBL structural all-electric readiness with central / low / high electrification trajectories
    local_ae = 0.55 * hp_ae_base[y] + 0.45 * pbl_ae_raw - 0.06 * gas_penalty * (1.0 - 0.5 * hp_prog[y])
    ae_mid = np.round(np.clip(local_ae, 0.15, 0.98), 3)
    local_ae_low = 0.45 * hp_ae_base_low[y] + 0.55 * pbl_ae_raw - 0.08 * gas_penalty * (1.0 - 0.5 * hp_prog_low[y])
    ae_low = np.round(np.clip(local_ae_low, 0.10, 0.95), 3)
    ae_low = np.minimum(ae_mid, ae_low)
    local_ae_high = 0.45 * hp_ae_base_high[y] + 0.55 * pbl_ae_raw_0bcm - 0.04 * gas_penalty * (1.0 - 0.5 * hp_prog_high[y])
    ae_high = np.round(np.clip(local_ae_high, 0.20, 0.99), 3)
    ae_high = np.maximum(ae_mid, ae_high)

    out[f"hp_ae_share_{y}"] = ae_mid
    out[f"hp_ae_share_low_{y}"] = ae_low
    out[f"hp_ae_share_high_{y}"] = ae_high

# ---------------------------------------------------------------------------
# 5. Small-Business KV Outlook (CBS 82117NED + II3050 services trend + damped HH scaling)
# ---------------------------------------------------------------------------
kv_2026 = np.where(np.isfinite(base_df["kv_nonres_kwh"]), base_df["kv_nonres_kwh"].to_numpy(dtype=float), 0.0)
kv_mult = {int(k): float(v) for k, v in traj["kv_services_elec_mult"].items()}
kv_elast = float(traj["kv_hh_elasticity"])
for y in years:
    hh_factor = np.maximum(0.85, 1.0 + kv_elast * (hh_mult_mid[y] - 1.0))
    out[f"kv_nonres_kwh_{y}"] = np.round(kv_2026 * kv_mult[y] * hh_factor, 0)

out = out.sort_values("district_code").reset_index(drop=True)

# Assert scenario band monotonicity across all districts & years
for y in years:
    assert (out[f"pv_pct_low_{y}"] <= out[f"pv_pct_{y}"]).all(), f"PV low > mid in {y}"
    assert (out[f"pv_pct_{y}"] <= out[f"pv_pct_high_{y}"]).all(), f"PV mid > high in {y}"
    assert (out[f"pv_feed_in_kwh_low_{y}"] <= out[f"pv_feed_in_kwh_{y}"]).all(), f"PV feed low > mid in {y}"
    assert (out[f"pv_feed_in_kwh_{y}"] <= out[f"pv_feed_in_kwh_high_{y}"]).all(), f"PV feed mid > high in {y}"
    assert (out[f"hp_gas_conv_pct_low_{y}"] <= out[f"hp_gas_conv_pct_{y}"]).all(), f"HP conv low > mid in {y}"
    assert (out[f"hp_gas_conv_pct_{y}"] <= out[f"hp_gas_conv_pct_high_{y}"]).all(), f"HP conv mid > high in {y}"
    assert (out[f"hp_ae_share_low_{y}"] <= out[f"hp_ae_share_{y}"]).all(), f"HP AE low > mid in {y}"
    assert (out[f"hp_ae_share_{y}"] <= out[f"hp_ae_share_high_{y}"]).all(), f"HP AE mid > high in {y}"

out.to_parquet(out_parquet, index=False)

# ---------------------------------------------------------------------------
# 6. QA Verification Report
# ---------------------------------------------------------------------------
lines = [
    "=== DISTRICT OUTLOOKS QA REPORT (2025-2050) ===",
    f"Total districts: {len(out):,} | Total outlook columns: {len(out.columns)}",
    f"Municipal pop forecast (CBS 85173NED) match: {n_unique_gm_matched}/{n_unique_gm_tot} municipalities ({n_gm_matched:,}/{len(out):,} districts)",
    f"PBL Startanalyse 2026 direct WK match: {n_pbl_direct:,}/{len(out):,} districts (remainder filled via GM/NL fallback)",
    "",
    "--- NATIONAL TRAJECTORY SUMMARY (ALL DISTRICTS) ---",
    f"2024 baseline: HH={hh_2024.sum()/1e6:.3f}M | PV_feed={np.sum(hh_2024 * F_2024)/1e9:.2f} TWh | KV_nonres={kv_2026.sum()/1e9:.2f} TWh",
]

for y in years:
    hh_y = out[f"hh_{y}"].to_numpy(dtype=float)
    w_hh = np.where(hh_y > 0, hh_y, 0.0)
    w_sum = max(1.0, w_hh.sum())
    pv_pct_m = np.sum(w_hh * out[f"pv_pct_{y}"]) / w_sum
    pv_gwp = np.sum(w_hh * (out[f"pv_pct_{y}"] / 100.0)) * pv_kwp_per_inst[y] / 1e6
    pv_twh = np.sum(w_hh * out[f"pv_feed_in_kwh_{y}"]) / 1e9
    hp_m = np.sum(w_hh * out[f"hp_gas_conv_pct_{y}"]) / w_sum
    ae_m = np.sum(w_hh * out[f"hp_ae_share_{y}"]) / w_sum
    bc_m = np.sum(w_hh * out[f"base_cons_mult_{y}"]) / w_sum
    kv_twh = out[f"kv_nonres_kwh_{y}"].sum() / 1e9
    lines.append(
        f"  {y}: HH={w_sum/1e6:.3f}M | PV={pv_pct_m:4.1f}% ({pv_gwp:5.2f} GWp, {pv_twh:5.2f} TWh feed) | "
        f"HP_gas_conv={hp_m:4.1f}% (AE={ae_m*100:4.1f}%) | BaseMult={bc_m:.3f} | KV={kv_twh:5.2f} TWh"
    )

# Verify Urban vs Rural differentiation on households & base consumption 2024 -> 2050
lines.append("")
lines.append("--- URBAN VS RURAL DIFFERENTIATION (2024 -> 2050) ---")
for lbl, mask in [
    ("Urban (1-2)", urb <= 2),
    ("Suburban (3)", urb == 3),
    ("Rural (4-5)", urb >= 4),
]:
    h24 = hh_2024[mask].sum()
    h50 = out.loc[mask, "hh_2050"].sum()
    bc50 = np.average(out.loc[mask, "base_cons_mult_2050"], weights=np.maximum(1.0, hh_2024[mask]))
    pv50 = np.average(out.loc[mask, "pv_pct_2050"], weights=np.maximum(1.0, hh_2024[mask]))
    hp50 = np.average(out.loc[mask, "hp_gas_conv_pct_2050"], weights=np.maximum(1.0, hh_2024[mask]))
    lines.append(
        f"  {lbl:<14}: HH {h24/1e6:.2f}M -> {h50/1e6:.2f}M ({(h50/max(1,h24)-1)*100:+4.1f}%) | "
        f"BaseMult2050={bc50:.3f} | PV2050={pv50:4.1f}% | HPconv2050={hp50:4.1f}%"
    )

lines.append("")
lines.append("--- SCENARIO BANDS SUMMARY (LAAG / MIDDEN / HOOG) ---")
for y in [2030, 2035, 2040, 2050]:
    parts = []
    for tag, hh_c, pv_c, kwp_d, hp_c, ae_c in [
        ("laag", f"hh_low_{y}", f"pv_pct_low_{y}", pv_kwp_low[y], f"hp_gas_conv_pct_low_{y}", f"hp_ae_share_low_{y}"),
        ("mid", f"hh_{y}", f"pv_pct_{y}", pv_kwp_per_inst[y], f"hp_gas_conv_pct_{y}", f"hp_ae_share_{y}"),
        ("hoog", f"hh_high_{y}", f"pv_pct_high_{y}", pv_kwp_high[y], f"hp_gas_conv_pct_high_{y}", f"hp_ae_share_high_{y}"),
    ]:
        wh = np.where(out[hh_c] > 0, out[hh_c], 0.0)
        ws = max(1.0, wh.sum())
        pv_m = np.sum(wh * out[pv_c]) / ws
        pv_g = np.sum(wh * (out[pv_c] / 100.0)) * kwp_d / 1e6
        hp_m = np.sum(wh * out[hp_c]) / ws
        ae_m = np.sum(wh * out[ae_c]) / ws * 100.0
        parts.append(f"{tag}: HH={ws/1e6:.2f}M PV={pv_m:4.1f}%({pv_g:4.1f}GWp) HP={hp_m:4.1f}%(AE {ae_m:4.1f}%)")
    lines.append(f"  {y}: " + " | ".join(parts))

out_qa.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"[build_district_outlooks] Wrote {len(out):,} districts x {len(out.columns)} cols -> {out_parquet}")
print("\n".join(lines[4:]))

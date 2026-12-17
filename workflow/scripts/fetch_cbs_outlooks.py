import json
from pathlib import Path

import numpy as np
import pandas as pd
import requests


def fetch_odata_all(url: str, params: dict | None = None) -> list[dict]:
    rows = []
    next_url = url
    first = True
    while next_url:
        resp = requests.get(next_url, params=params if first else None, timeout=120)
        resp.raise_for_status()
        payload = resp.json()
        rows.extend(payload.get("value", []))
        next_url = payload.get("odata.nextLink")
        first = False
    return rows


cbs_tables = dict(snakemake.params.cbs_tables)
mergers = {str(k).strip(): [str(v).strip() for v in vals] for k, vals in dict(snakemake.params.mergers).items()}
out_parquet = Path(snakemake.output.municipal_parquet).resolve()
out_json = Path(snakemake.output.anchors_json).resolve()
out_parquet.parent.mkdir(parents=True, exist_ok=True)

# 1. CBS 85173NED: Regional population forecast 2023-2050 (query per year x interval to stay well under CBS 10,000-row cap)
t_pop = cbs_tables["regional_pop_forecast"]
print(f"[fetch_cbs_outlooks] Fetching {t_pop} (regional population forecast 2024-2050) ...")
target_years = [2024, 2025, 2026, 2030, 2035, 2040, 2045, 2050]
yr_filter = " or ".join(f"Perioden eq '{y}JJ00'" for y in target_years)
pop_rows = []
for iv in ["MW00000", "MOG0067", "MBG0067"]:
    pop_rows.extend(
        fetch_odata_all(
            f"https://opendata.cbs.nl/ODataApi/odata/{t_pop}/TypedDataSet",
            params={
                "$filter": f"Leeftijd eq '10000' and PrognoseInterval eq '{iv}' and ({yr_filter})",
                "$select": "RegioIndeling2021,PrognoseInterval,Perioden,TotaleBevolking_1",
            },
        )
    )
pop_df = pd.DataFrame(pop_rows)
pop_df["region_code"] = pop_df["RegioIndeling2021"].astype(str).str.strip()
pop_df["interval"] = pop_df["PrognoseInterval"].astype(str).str.strip()
pop_df["year"] = pop_df["Perioden"].astype(str).str.slice(0, 4).astype(int)
pop_df["pop"] = pd.to_numeric(pop_df["TotaleBevolking_1"], errors="coerce")
pop_df = pop_df[pop_df["region_code"].str.startswith(("GM", "CR", "NL")) & pop_df["pop"].notna()].copy()

# Synthesize merged 2024 municipalities from 2021 constituent GM codes
extra_pop = []
existing_pop_gms = set(pop_df["region_code"])
for new_gm, old_gms in mergers.items():
    if new_gm in existing_pop_gms:
        continue
    sub = pop_df[pop_df["region_code"].isin(old_gms)]
    if sub.empty:
        continue
    grp = sub.groupby(["interval", "year"], as_index=False)["pop"].sum()
    grp["region_code"] = new_gm
    extra_pop.append(grp)
if extra_pop:
    pop_df = pd.concat([pop_df[["region_code", "interval", "year", "pop"]]] + extra_pop, ignore_index=True)
else:
    pop_df = pop_df[["region_code", "interval", "year", "pop"]].copy()

# Keep MW00000 (central), MOG0067 (low 67%), MBG0067 (high 67%)
pop_piv = (
    pop_df[pop_df["interval"].isin(["MW00000", "MOG0067", "MBG0067"])]
    .pivot_table(index=["region_code", "year"], columns="interval", values="pop", aggfunc="first")
    .reset_index()
    .rename(columns={"MW00000": "pop_mid", "MOG0067": "pop_low", "MBG0067": "pop_high"})
)

# 2. CBS 86030NED: National household forecast 2025-2070 -> persons per household ratio
t_hh = cbs_tables["national_hh_forecast"]
print(f"[fetch_cbs_outlooks] Fetching {t_hh} (national household forecast 2025-2050) ...")
hh_rows = fetch_odata_all(
    f"https://opendata.cbs.nl/ODataApi/odata/{t_hh}/TypedDataSet",
    params={"$select": "Perioden,TotaalPersonenInParticuliereHuish_2,TotaalParticuliereHuishoudens_9"},
)
hh_df = pd.DataFrame(hh_rows)
hh_df["year"] = hh_df["Perioden"].astype(str).str.slice(0, 4).astype(int)
hh_df["persons_priv"] = pd.to_numeric(hh_df["TotaalPersonenInParticuliereHuish_2"], errors="coerce")
hh_df["households_nl"] = pd.to_numeric(hh_df["TotaalParticuliereHuishoudens_9"], errors="coerce")
hh_df["pph"] = hh_df["persons_priv"] / hh_df["households_nl"]
hh_df = hh_df[(hh_df["year"] >= 2025) & (hh_df["year"] <= 2050)].sort_values("year").reset_index(drop=True)

pph_map = dict(zip(hh_df["year"], hh_df["pph"]))
# Smoothly anchor 2024 pph via 2025->2026 step so 2024->2025 ratio matches national trend
pph_2024 = 2.0 * pph_map[2025] - pph_map[2026]
pph_map[2024] = pph_2024
hh_nl_map = dict(zip(hh_df["year"], hh_df["households_nl"]))

# 3. CBS 85005NED: Municipal residential PV stock (E007037 = Woningen, 2024-2026)
t_pv = cbs_tables["municipal_solar_pv"]
print(f"[fetch_cbs_outlooks] Fetching {t_pv} (municipal residential solar PV 2024-2026) ...")
pv_rows = fetch_odata_all(
    f"https://opendata.cbs.nl/ODataApi/odata/{t_pv}/TypedDataSet",
    params={
        "$filter": "startswith(SectorEnVermogensklasse,'E007037') and Perioden ge '2024JJ00'",
        "$select": "RegioS,Perioden,Installaties_1,OpgesteldVermogenVanZonnepanelen_2,OpgesteldVermogenOmvormers_3",
    },
)
pv_df = pd.DataFrame(pv_rows)
pv_df["region_code"] = pv_df["RegioS"].astype(str).str.strip()
pv_df["year"] = pv_df["Perioden"].astype(str).str.slice(0, 4).astype(int)
pv_df["pv_inst"] = pd.to_numeric(pv_df["Installaties_1"], errors="coerce")
pv_df["pv_kwp"] = pd.to_numeric(pv_df["OpgesteldVermogenVanZonnepanelen_2"], errors="coerce")
pv_df["pv_inv_kw"] = pd.to_numeric(pv_df["OpgesteldVermogenOmvormers_3"], errors="coerce")
pv_df = pv_df[pv_df["region_code"].str.startswith(("GM", "NL")) & (pv_df["year"] >= 2022)].copy()

extra_pv = []
for new_gm, old_gms in mergers.items():
    sub_new = pv_df[(pv_df["region_code"] == new_gm) & (pv_df["year"] >= 2024) & pv_df["pv_inst"].notna()]
    if len(sub_new) >= 2:
        continue
    sub = pv_df[pv_df["region_code"].isin(old_gms)]
    if sub.empty:
        continue
    grp = sub.groupby("year", as_index=False)[["pv_inst", "pv_kwp", "pv_inv_kw"]].sum(min_count=1)
    grp["region_code"] = new_gm
    extra_pv.append(grp)
if extra_pv:
    pv_df = pd.concat([pv_df[["region_code", "year", "pv_inst", "pv_kwp", "pv_inv_kw"]]] + extra_pv, ignore_index=True)
else:
    pv_df = pv_df[["region_code", "year", "pv_inst", "pv_kwp", "pv_inv_kw"]].copy()

# Merge municipal pop forecast & municipal PV history into one clean parquet
muni = pop_piv.merge(pv_df, on=["region_code", "year"], how="outer")
muni["nl_pph"] = muni["year"].map(pph_map)
muni["nl_households"] = muni["year"].map(hh_nl_map)
muni = muni.sort_values(["region_code", "year"]).reset_index(drop=True)
muni.to_parquet(out_parquet, index=False)

# 4. Empirical national anchors from 85523NED (HPs), 81528NED (dwelling kWh), 82117NED (services kWh)
t_hp = cbs_tables["national_heat_pumps"]
print(f"[fetch_cbs_outlooks] Fetching {t_hp} (national heat pump stock) ...")
hp_rows = fetch_odata_all(
    f"https://opendata.cbs.nl/ODataApi/odata/{t_hp}/TypedDataSet",
    params={
        "$filter": "startswith(Sector,'E007037') and Perioden ge '2020JJ00'",
        "$select": "Warmtepompen,Perioden,OpgesteldeWarmtepompenEindeVanJaar_3",
    },
)
hp_df = pd.DataFrame(hp_rows)
hp_df["code"] = hp_df["Warmtepompen"].astype(str).str.strip()
hp_df["year"] = hp_df["Perioden"].astype(str).str.slice(0, 4).astype(int)
hp_df["stock"] = pd.to_numeric(hp_df["OpgesteldeWarmtepompenEindeVanJaar_3"], errors="coerce")
hp_piv = hp_df.pivot(index="year", columns="code", values="stock")

hp_anchors = {}
nz = lambda v: 0.0 if (v is None or pd.isna(v)) else float(v)
for y, row in hp_piv.iterrows():
    # Hydronic residential HPs (exclude A043949 air-to-air split AC units)
    gs = nz(row.get("A043945"))
    aw = nz(row.get("A043950"))
    gs_h = nz(row.get("A052045"))
    aw_h = nz(row.get("A052046"))
    hyd = gs + aw
    hyb = gs_h + aw_h
    ae = max(0.0, hyd - hyb)
    hp_anchors[int(y)] = {
        "hydronic_total": int(round(hyd)),
        "all_electric_hydronic": int(round(ae)),
        "hybrid_hydronic": int(round(hyb)),
        "all_electric_share_of_hydronic": round(ae / hyd, 4) if hyd > 0 else None,
        "air_to_air_total": int(round(nz(row.get("A043949")))),
    }

t_dw = cbs_tables["dwelling_type_energy"]
print(f"[fetch_cbs_outlooks] Fetching {t_dw} (electricity by dwelling type) ...")
dw_rows = fetch_odata_all(
    f"https://opendata.cbs.nl/ODataApi/odata/{t_dw}/TypedDataSet",
    params={"$filter": "startswith(RegioS,'NL01')"},
)
dw_df = pd.DataFrame(dw_rows)
dw_df["wtype"] = dw_df["Woningkenmerken"].astype(str).str.strip()
dw_df["year"] = dw_df["Perioden"].astype(str).str.slice(0, 4).astype(int)
dw_anchors = {}
for y in sorted(dw_df["year"].unique()):
    sub = dw_df[dw_df["year"] == y].set_index("wtype")
    dw_anchors[int(y)] = {
        k: {
            "gross_delivery_kwh": float(sub.loc[k, "GemiddeldeElektriciteitslevering_2"])
            if pd.notna(sub.loc[k, "GemiddeldeElektriciteitslevering_2"]) else None,
            "net_delivery_kwh": float(sub.loc[k, "GemiddeldeNettoElektriciteitslevering_3"])
            if pd.notna(sub.loc[k, "GemiddeldeNettoElektriciteitslevering_3"]) else None,
        }
        for k in ["T001100", "ZW25810", "ZW25805", "ZW25806", "ZW10300", "ZW10320"]
        if k in sub.index
    }

t_srv = cbs_tables["services_sector_energy"]
print(f"[fetch_cbs_outlooks] Fetching {t_srv} (commercial/services electricity) ...")
srv_rows = fetch_odata_all(
    f"https://opendata.cbs.nl/ODataApi/odata/{t_srv}/TypedDataSet",
    params={"$filter": "startswith(BedrijfstakkenBranchesSBI2008,'300006') or startswith(BedrijfstakkenBranchesSBI2008,'300009') or startswith(BedrijfstakkenBranchesSBI2008,'300010')"},
)
srv_df = pd.DataFrame(srv_rows)
srv_df["year"] = srv_df["Perioden"].astype(str).str.slice(0, 4).astype(int)
srv_df["kwh"] = pd.to_numeric(srv_df["GeleverdeElektriciteit_2"], errors="coerce")
srv_tot = srv_df.groupby("year")["kwh"].sum().to_dict()

anchors = {
    "pph_by_year": {str(k): round(float(v), 5) for k, v in sorted(pph_map.items())},
    "nl_households_by_year": {str(k): int(round(float(v))) for k, v in sorted(hh_nl_map.items())},
    "hp_stock_by_year": {str(k): v for k, v in sorted(hp_anchors.items())},
    "dwelling_elec_by_year": {str(k): v for k, v in sorted(dw_anchors.items()) if k >= 2018},
    "services_elec_mln_kwh_by_year": {str(int(k)): round(float(v), 1) for k, v in sorted(srv_tot.items()) if int(k) >= 2015},
}
out_json.write_text(json.dumps(anchors, indent=2), encoding="utf-8")
print(
    f"[fetch_cbs_outlooks] Wrote {len(muni):,} municipal-year rows -> {out_parquet} & national anchors -> {out_json}"
)

from pathlib import Path
import pandas as pd
import requests

table_id = snakemake.params.table_id
out_parquet = Path(snakemake.output.parquet).resolve()
meta_csv = Path(snakemake.output.metadata_csv).resolve()
out_parquet.parent.mkdir(parents=True, exist_ok=True)

BASE = f"https://opendata.cbs.nl/ODataApi/odata/{table_id}"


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


print(f"[fetch_cbs_kwb] Fetching DataProperties for CBS table {table_id} ...")
props = pd.DataFrame(fetch_odata_all(f"{BASE}/DataProperties"))
props_export = props[[c for c in ["Key", "Title", "Unit", "Type", "Description"] if c in props.columns]]
props_export.to_csv(meta_csv, index=False, encoding="utf-8-sig")

dim_rows = fetch_odata_all(f"{BASE}/WijkenEnBuurten")
dim_df = pd.DataFrame(dim_rows)
dim_df["district_code"] = dim_df["Key"].astype(str).str.strip()
dim_lookup = dim_df.set_index("district_code")["Title"].to_dict()

TARGET_PATTERNS = {
    "municipality_name": [r"^Gemeentenaam_"],
    "households_total": [r"^HuishoudensTotaal_"],
    "population_density_per_km2": [r"^Bevolkingsdichtheid_"],
    "dwelling_stock": [r"^Woningvoorraad_"],
    "pct_single_family_homes": [r"^PercentageEengezinswoning_"],
    "pct_multi_family_homes": [r"^PercentageMeergezinswoning_"],
    "pct_owner_occupied": [r"^Koopwoningen_"],
    "pct_rental_total": [r"^HuurwoningenTotaal_"],
    "avg_electricity_delivery_kwh": [
        r"^GemiddeldeElektriciteitslevering_",
        r"^GemiddeldElektriciteitsverbruikTotaal_",
        r"Gemiddeld.*Elektriciteitsverbruik",
    ],
    "avg_electricity_feed_in_kwh": [
        r"Teruglevering",
        r"Elektriciteitsteruglevering",
    ],
    "dwellings_with_solar_pv": [
        r"Zonnepanelen",
        r"Zonnestroom",
    ],
    "dwellings_mainly_electric_heating": [
        r"Elektrisch.*Verwarm",
        r"HoofdzakelijkElektrisch",
    ],
    "avg_natural_gas_m3": [r"^GemiddeldAardgasverbruik_"],
    "dwellings_district_heating_pct": [r"^PercentageWoningenMetStadsverwarming_"],
    "dwellings_gas_free_pct": [r"^AardgasvrijeWoningen_"],
    "dwellings_natural_gas_pct": [r"^Aardgaswoningen_"],
    "private_passenger_cars": [r"^PersonenautoSParticulieren_", r"^PersonenautoSTotaal_", r"^PersonenautosTotaal_"],
    "private_cars_per_household": [r"^PersonenautoSParticulierenPerHh_", r"^PersonenautoSPerHuishouden_", r"^PersonenautosPerHuishouden_"],
    "private_cars_per_km2": [r"^PersonenautoSParticulierenOppervlakte_", r"^PersonenautoSNaarOppervlakte_", r"^PersonenautosNaarOppervlakte_"],
    "total_area_ha": [r"^OppervlakteTotaal_"],
    "urbanity_level_1_5": [r"^MateVanStedelijkheid_"],
    "address_density_per_km2": [r"^Omgevingsadressendichtheid_"],
}

topics = props[props["Type"].isin(["Topic", "GeoDetail"]) | props["Key"].str.contains("_", na=False)].copy()
resolved = {}
missing_targets = []

for target, patterns in TARGET_PATTERNS.items():
    matched_key = None
    matched_title = None
    for pat in patterns:
        m = topics[topics["Key"].astype(str).str.contains(pat, case=False, regex=True, na=False)]
        if m.empty:
            m = topics[topics["Title"].astype(str).str.contains(pat, case=False, regex=True, na=False)]
        if not m.empty:
            matched_key = m.iloc[0]["Key"]
            matched_title = m.iloc[0]["Title"]
            break
    if matched_key:
        resolved[target] = matched_key
        print(f"  [match] {target:<36} <- {matched_key} ({matched_title})")
    else:
        missing_targets.append(target)
        print(f"  [WARN]  {target:<36} <- NOT FOUND (check {meta_csv.name})")

select_cols = ["WijkenEnBuurten"] + list(dict.fromkeys(resolved.values()))
print(f"[fetch_cbs_kwb] Downloading district rows ({len(select_cols)} columns) ...")
raw_rows = fetch_odata_all(
    f"{BASE}/TypedDataSet",
    params={
        "$filter": "startswith(WijkenEnBuurten,'WK')",
        "$select": ",".join(select_cols),
    },
)

raw_df = pd.DataFrame(raw_rows)
if raw_df.empty:
    raise RuntimeError(f"CBS OData returned 0 district rows for {table_id}")

out = pd.DataFrame()
out["district_code"] = raw_df["WijkenEnBuurten"].astype(str).str.strip()
out["district_name"] = out["district_code"].map(dim_lookup)
out["municipality_code"] = "GM" + out["district_code"].str.slice(2, 6)

for target in TARGET_PATTERNS:
    if target in resolved and resolved[target] in raw_df.columns:
        series = raw_df[resolved[target]]
        if target == "municipality_name":
            out[target] = series.where(series.notna()).astype("string").str.strip()
        else:
            out[target] = pd.to_numeric(series, errors="coerce")
    else:
        out[target] = pd.NA

out = out.sort_values("district_code").reset_index(drop=True)
out.to_parquet(out_parquet, index=False)

print(
    f"[fetch_cbs_kwb] Wrote {len(out):,} districts to {out_parquet} | "
    f"Missing target columns: {len(missing_targets)}"
)

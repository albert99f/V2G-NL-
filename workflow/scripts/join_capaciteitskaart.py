from pathlib import Path
import geopandas as gpd
import pandas as pd

cap_path = Path(snakemake.input.capaciteitskaart)
pdok_path = Path(snakemake.input.pdok)
out_parquet = Path(snakemake.output.parquet)
out_qa = Path(snakemake.output.qa_report)
cbs_year = int(snakemake.params.cbs_year)

out_parquet.parent.mkdir(parents=True, exist_ok=True)
out_qa.parent.mkdir(parents=True, exist_ok=True)

wijken = gpd.read_file(pdok_path)[["district_code", "district_name_pdok", "municipality_name_pdok", "geometry"]]
if str(wijken.crs).upper() != "EPSG:28992":
    wijken = wijken.to_crs("EPSG:28992")
wijken["geometry"] = wijken.geometry.make_valid()
wijken["wk_area"] = wijken.geometry.area.clip(lower=1.0)

cap = gpd.read_file(cap_path)
if str(cap.crs).upper() != "EPSG:28992":
    cap = cap.to_crs("EPSG:28992")
cap["geometry"] = cap.geometry.make_valid()

vg_name = cap.get("voedingsgebied_naam", pd.Series("", index=cap.index)).fillna("").astype(str).str.strip()
cap_valid = cap[(vg_name != "") & (vg_name != "0")].copy()

cap_cols = [
    c
    for c in [
        "voedingsgebied_id",
        "voedingsgebied_naam",
        "RNB",
        "afname",
        "opwek",
        "wachtrij_afname",
        "wachtrij_invoeding",
        "unieke_verzoeken_afname",
        "unieke_verzoeken_invoeding",
    ]
    if c in cap_valid.columns
]

ov = gpd.overlay(
    wijken[["district_code", "wk_area", "geometry"]],
    cap_valid[cap_cols + ["geometry"]],
    how="intersection",
    keep_geom_type=False,
)
ov["inter_area"] = ov.geometry.area
ov["share"] = ov["inter_area"] / ov["wk_area"]

ov_sorted = ov.sort_values(["district_code", "inter_area"], ascending=[True, False])
dom = ov_sorted.drop_duplicates(subset=["district_code"], keep="first").copy()

sig = ov[ov["share"] >= 0.05].copy()
if sig.empty:
    sig = ov
agg_max = ov.groupby("district_code", as_index=False).agg(
    cap_overlap_pct=("share", lambda s: min(100.0, float(s.sum()) * 100.0)),
    cap_n_feeders=("inter_area", "count"),
)
sig_max = sig.groupby("district_code", as_index=False).agg(
    cap_afname_max=("afname", "max"),
    cap_opwek_max=("opwek", "max"),
)

res = pd.DataFrame({"district_code": wijken["district_code"].values})
dom_ren = pd.DataFrame({
    "district_code": dom["district_code"].values,
    "cap_voedingsgebied": dom["voedingsgebied_naam"].values,
    "cap_voedingsgebied_id": dom["voedingsgebied_id"].values if "voedingsgebied_id" in dom.columns else pd.NA,
    "cap_rnb": dom["RNB"].values if "RNB" in dom.columns else pd.NA,
    "cap_afname_code": pd.to_numeric(dom["afname"], errors="coerce").values,
    "cap_opwek_code": pd.to_numeric(dom["opwek"], errors="coerce").values,
    "cap_wachtrij_afname_mw": pd.to_numeric(dom["wachtrij_afname"], errors="coerce").values
    if "wachtrij_afname" in dom.columns
    else pd.NA,
    "cap_wachtrij_invoeding_mw": pd.to_numeric(dom["wachtrij_invoeding"], errors="coerce").values
    if "wachtrij_invoeding" in dom.columns
    else pd.NA,
    "cap_verzoeken_afname": pd.to_numeric(dom["unieke_verzoeken_afname"], errors="coerce").values
    if "unieke_verzoeken_afname" in dom.columns
    else pd.NA,
    "cap_verzoeken_invoeding": pd.to_numeric(dom["unieke_verzoeken_invoeding"], errors="coerce").values
    if "unieke_verzoeken_invoeding" in dom.columns
    else pd.NA,
    "cap_dom_share_pct": (dom["share"].values * 100.0).clip(0.0, 100.0),
})

res = (
    res.merge(dom_ren, on="district_code", how="left")
    .merge(sig_max, on="district_code", how="left")
    .merge(agg_max, on="district_code", how="left")
    .sort_values("district_code")
    .reset_index(drop=True)
)
res.to_parquet(out_parquet, index=False)

# QA summary
labels = {
    -1: "-1 (pending/NA)",
    0: "0 (available, no queue)",
    1: "1 (limited, no queue)",
    2: "2 (under investigation, queue)",
    3: "3 (shortage, queue)",
}
lines = []
lines.append(f"=== NETBEHEER NEDERLAND CAPACITEITSKAART V2 SPATIAL JOIN QA (CBS {cbs_year}) ===")
lines.append(f"Raw feeder polygons:   {len(cap):,} | Valid named feeders: {len(cap_valid):,}")
lines.append(f"Districts matched:     {res['cap_voedingsgebied'].notna().sum():,} / {len(res):,}")
lines.append(f"Median dominant share: {res['cap_dom_share_pct'].median():.1f}%")
lines.append("")
lines.append("--- 1. IMPORT (AFNAME) CONGESTION CODE ACROSS DISTRICTS ---")
for code, cnt in res["cap_afname_code"].value_counts(dropna=False).sort_index().items():
    lbl = labels.get(int(code), str(code)) if pd.notna(code) else "Unmatched"
    lines.append(f"  {lbl:<34} districts={cnt:>4,}")
lines.append("")
lines.append("--- 2. FEED-IN (OPWEK) CONGESTION CODE ACROSS DISTRICTS ---")
for code, cnt in res["cap_opwek_code"].value_counts(dropna=False).sort_index().items():
    lbl = labels.get(int(code), str(code)) if pd.notna(code) else "Unmatched"
    lines.append(f"  {lbl:<34} districts={cnt:>4,}")
lines.append("")
if "cap_rnb" in res.columns:
    lines.append("--- 3. BY RNB (CAPACITEITSKAART) ---")
    for rnb, grp in res.groupby("cap_rnb"):
        n_afn = int((grp["cap_afname_code"] >= 2).sum())
        n_opw = int((grp["cap_opwek_code"] >= 2).sum())
        lines.append(
            f"  {str(rnb):<20} districts={len(grp):>4,} | afname>=2={n_afn:>4,} ({n_afn/len(grp)*100:>4.1f}%) "
            f"| opwek>=2={n_opw:>4,} ({n_opw/len(grp)*100:>4.1f}%)"
        )

out_qa.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"[Capaciteitskaart] Joined {res['cap_voedingsgebied'].notna().sum():,} / {len(res):,} districts -> {out_parquet}")

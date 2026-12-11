from pathlib import Path
import geopandas as gpd
import pandas as pd

wijken = gpd.read_file(snakemake.input.wijken_gpkg, layer="wijken")
cbs = pd.read_parquet(snakemake.input.cbs_parquet)
elaad = pd.read_parquet(snakemake.input.elaad_parquet)
report_path = Path(snakemake.output.report).resolve()
report_path.parent.mkdir(parents=True, exist_ok=True)

s_pdok = set(wijken["district_code"].dropna().astype(str).str.strip())
s_cbs = set(cbs["district_code"].dropna().astype(str).str.strip())
s_elaad = set(elaad["district_code"].dropna().astype(str).str.strip())

only_pdok_vs_cbs = sorted(s_pdok - s_cbs)
only_cbs_vs_pdok = sorted(s_cbs - s_pdok)
only_elaad_vs_cbs = sorted(s_elaad - s_cbs)
only_cbs_vs_elaad = sorted(s_cbs - s_elaad)

unmatched_ev = elaad[elaad["district_code"].isin(only_elaad_vs_cbs)]
unmatched_ev_2026 = unmatched_ev[
    (unmatched_ev["jaar"] == 2026) & (unmatched_ev["scenario"] == "midden")
]["n_ev"].sum()

lines = [
    f"=== DISTRICT CODE ALIGNMENT QA (CBS YEAR {snakemake.params.year}) ===",
    f"PDOK wijken polygons:          {len(s_pdok):,}",
    f"CBS KWB districts:             {len(s_cbs):,}",
    f"ElaadNL unique districts:      {len(s_elaad):,}",
    "",
    f"PDOK vs CBS exact match:       {len(s_pdok & s_cbs):,}",
    f"  In PDOK only (not in CBS):   {len(only_pdok_vs_cbs):,}  sample={only_pdok_vs_cbs[:10]}",
    f"  In CBS only (not in PDOK):   {len(only_cbs_vs_pdok):,}  sample={only_cbs_vs_pdok[:10]}",
    "",
    f"ElaadNL vs CBS exact match:    {len(s_elaad & s_cbs):,}",
    f"  In ElaadNL only (not CBS):   {len(only_elaad_vs_cbs):,}  sample={only_elaad_vs_cbs[:10]}",
    f"  In CBS only (not ElaadNL):   {len(only_cbs_vs_elaad):,}  sample={only_cbs_vs_elaad[:10]}",
    f"  Unmatched ElaadNL 2026 midden EVs: {unmatched_ev_2026:,.1f}",
    "",
    "--- CBS KWB NON-NULL COVERAGE (%) ---",
]

for col in cbs.columns:
    pct = 100.0 * cbs[col].notna().mean()
    lines.append(f"  {col:<38} {pct:6.1f}% non-null")

report_text = "\n".join(lines) + "\n"
report_path.write_text(report_text, encoding="utf-8")
print(report_text)

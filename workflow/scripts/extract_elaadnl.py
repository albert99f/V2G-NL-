from pathlib import Path
import duckdb

csv_path = Path(snakemake.input.csv).resolve()
out_path = Path(snakemake.output.parquet).resolve()
out_path.parent.mkdir(parents=True, exist_ok=True)

if not csv_path.exists():
    raise FileNotFoundError(
        f"ElaadNL CSV not found: {csv_path}\n"
        "Update elaadnl.raw_csv in config/config.yaml to the exact local/OneDrive path."
    )

years = [int(y) for y in snakemake.params.years]
scenarios = [str(s) for s in snakemake.params.scenarios]
modalities = [str(m) for m in snakemake.params.modalities]

con = duckdb.connect()

csv_str = csv_path.as_posix().replace("'", "''")
out_str = out_path.as_posix().replace("'", "''")

query = f"""
WITH filtered AS (
    SELECT
        trim(cbs_buurt_code) AS cbs_buurt_code,
        'WK' || substr(trim(cbs_buurt_code), 3, 6) AS district_code,
        trim(cbs_gemeente_code) AS municipality_code,
        trim(gemeente_naam) AS municipality_name,
        trim(dso) AS dso,
        CAST(jaar AS INTEGER) AS jaar,
        trim(scenario) AS scenario,
        trim(modaliteit) AS modaliteit,
        trim(laadlocatie) AS laadlocatie,
        CAST(n_ev AS DOUBLE) AS n_ev,
        CAST(n_laadpunten AS DOUBLE) AS n_laadpunten,
        CAST(elektriciteitsvraag_per_modaliteit_MWh AS DOUBLE) AS elec_mod_mwh,
        CAST(elektriciteitsvraag_per_locatie_per_modaliteit_MWh AS DOUBLE) AS elec_loc_mod_mwh
    FROM read_csv_auto('{csv_str}', header=true, delim=',', quote='"', escape='"')
    WHERE list_contains(?, CAST(jaar AS INTEGER))
      AND list_contains(?, trim(scenario))
      AND list_contains(?, trim(modaliteit))
),
buurt_dedup AS (
    -- Deduplicate buurt-level totals repeated across every laadlocatie row
    SELECT
        cbs_buurt_code,
        ANY_VALUE(district_code) AS district_code,
        ANY_VALUE(municipality_code) AS municipality_code,
        ANY_VALUE(municipality_name) AS municipality_name,
        ANY_VALUE(dso) AS dso,
        jaar,
        scenario,
        modaliteit,
        MAX(n_ev) AS n_ev,
        MAX(elec_mod_mwh) AS elec_mod_mwh
    FROM filtered
    GROUP BY cbs_buurt_code, jaar, scenario, modaliteit
),
district_ev AS (
    SELECT
        district_code,
        ANY_VALUE(municipality_code) AS municipality_code,
        ANY_VALUE(municipality_name) AS municipality_name,
        string_agg(DISTINCT dso, '/' ORDER BY dso) AS dso,
        jaar,
        scenario,
        modaliteit,
        COUNT(*) AS n_buurten,
        SUM(COALESCE(n_ev, 0.0)) AS n_ev,
        SUM(COALESCE(elec_mod_mwh, 0.0)) AS elec_MWh_modaliteit_check
    FROM buurt_dedup
    GROUP BY district_code, jaar, scenario, modaliteit
),
district_loc AS (
    SELECT
        district_code,
        jaar,
        scenario,
        modaliteit,
        SUM(COALESCE(elec_loc_mod_mwh, 0.0)) AS elec_MWh_all_locations,
        SUM(CASE WHEN laadlocatie = 'thuis' THEN COALESCE(elec_loc_mod_mwh, 0.0) ELSE 0.0 END) AS elec_MWh_thuis,
        SUM(CASE WHEN laadlocatie = 'publiek' THEN COALESCE(elec_loc_mod_mwh, 0.0) ELSE 0.0 END) AS elec_MWh_publiek,
        SUM(CASE WHEN laadlocatie = 'semi-publiek' THEN COALESCE(elec_loc_mod_mwh, 0.0) ELSE 0.0 END) AS elec_MWh_semi_publiek,
        SUM(CASE WHEN laadlocatie = 'werk' THEN COALESCE(elec_loc_mod_mwh, 0.0) ELSE 0.0 END) AS elec_MWh_werk,
        SUM(CASE WHEN laadlocatie = 'binnenstedelijk snelladen' THEN COALESCE(elec_loc_mod_mwh, 0.0) ELSE 0.0 END) AS elec_MWh_snelladen,
        SUM(CASE WHEN laadlocatie = 'thuis' THEN COALESCE(n_laadpunten, 0.0) ELSE 0.0 END) AS laadpunten_thuis,
        SUM(CASE WHEN laadlocatie = 'publiek' THEN COALESCE(n_laadpunten, 0.0) ELSE 0.0 END) AS laadpunten_publiek
    FROM filtered
    GROUP BY district_code, jaar, scenario, modaliteit
)
SELECT
    e.district_code,
    e.municipality_code,
    e.municipality_name,
    e.dso,
    e.jaar,
    e.scenario,
    e.modaliteit,
    e.n_buurten,
    e.n_ev,
    l.elec_MWh_all_locations,
    l.elec_MWh_thuis,
    l.elec_MWh_publiek,
    l.elec_MWh_semi_publiek,
    l.elec_MWh_werk,
    l.elec_MWh_snelladen,
    l.laadpunten_thuis,
    l.laadpunten_publiek,
    ABS(e.elec_MWh_modaliteit_check - l.elec_MWh_all_locations) AS qa_mwh_diff
FROM district_ev e
LEFT JOIN district_loc l
  USING (district_code, jaar, scenario, modaliteit)
ORDER BY e.district_code, e.jaar, e.scenario, e.modaliteit
"""

con.execute(
    f"COPY ({query}) TO '{out_str}' (FORMAT PARQUET, COMPRESSION ZSTD)",
    [years, scenarios, modalities],
)

max_diff, n_rows, n_dist = con.execute(
    f"SELECT MAX(qa_mwh_diff), COUNT(*), COUNT(DISTINCT district_code) FROM read_parquet('{out_str}')"
).fetchone()
print(
    f"[extract_elaadnl] Wrote {n_rows:,} rows ({n_dist:,} unique districts) to {out_path} | "
    f"Max MWh reconciliation diff: {max_diff:.6f}"
)

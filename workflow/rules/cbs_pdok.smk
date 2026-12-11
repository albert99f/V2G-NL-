CBS_YEAR = config["cbs"]["year"]
CBS_TABLE = config["cbs"]["tables"][CBS_YEAR]
PDOK_ATOM_URL = config["cbs"]["pdok_atom_url_template"].format(year=CBS_YEAR)


rule fetch_pdok_wijken:
    output:
        raw_gpkg=f"data/raw/pdok_wijkenbuurten_{CBS_YEAR}.gpkg",
        wijken_gpkg=f"data/processed/pdok_wijken_{CBS_YEAR}.gpkg"
    params:
        atom_url=PDOK_ATOM_URL,
        year=CBS_YEAR
    script:
        "../scripts/fetch_pdok_wijken.py"


rule fetch_cbs_kwb:
    output:
        parquet=f"data/processed/cbs_kwb_districts_{CBS_YEAR}.parquet",
        metadata_csv=f"data/processed/cbs_kwb_metadata_{CBS_YEAR}.csv"
    params:
        table_id=CBS_TABLE,
        year=CBS_YEAR
    script:
        "../scripts/fetch_cbs_kwb.py"


rule check_code_alignment:
    input:
        wijken_gpkg=f"data/processed/pdok_wijken_{CBS_YEAR}.gpkg",
        cbs_parquet=f"data/processed/cbs_kwb_districts_{CBS_YEAR}.parquet",
        elaad_parquet="data/processed/elaadnl_districts.parquet"
    output:
        report=f"data/processed/qa_code_alignment_{CBS_YEAR}.txt"
    params:
        year=CBS_YEAR
    script:
        "../scripts/check_code_alignment.py"

CAP_URL = config["validation"]["capaciteitskaart_url"]
CAP_PAGE_SIZE = config["validation"]["page_size"]


rule fetch_capaciteitskaart:
    output:
        gpkg="data/raw/capaciteitskaart_v2.gpkg",
        meta="data/raw/capaciteitskaart_v2.meta.json",
    params:
        url=CAP_URL,
        page_size=CAP_PAGE_SIZE,
    script:
        "../scripts/fetch_capaciteitskaart.py"


rule join_capaciteitskaart:
    input:
        capaciteitskaart="data/raw/capaciteitskaart_v2.gpkg",
        pdok=f"data/processed/pdok_wijken_{CBS_YEAR}.gpkg",
    output:
        parquet=f"data/processed/district_dso_congestion_{CBS_YEAR}.parquet",
        qa_report=f"data/processed/qa_capaciteitskaart_{CBS_YEAR}.txt",
    params:
        cbs_year=CBS_YEAR,
    script:
        "../scripts/join_capaciteitskaart.py"

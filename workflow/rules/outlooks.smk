rule fetch_pbl_startanalyse:
    output:
        parquet="data/processed/pbl_startanalyse_districts_2026.parquet",
    params:
        index_url=config["outlooks"]["pbl_startanalyse"]["index_url"],
        raw_dir=config["outlooks"]["pbl_startanalyse"]["raw_dir"],
    script:
        "../scripts/fetch_pbl_startanalyse.py"


rule fetch_cbs_outlooks:
    output:
        municipal_parquet="data/processed/cbs_outlook_municipal.parquet",
        anchors_json="data/processed/cbs_national_anchors.json",
    params:
        cbs_tables=config["outlooks"]["cbs_tables"],
        mergers=config["outlooks"]["municipal_mergers_2021_to_2024"],
    script:
        "../scripts/fetch_cbs_outlooks.py"


rule build_district_outlooks:
    input:
        cbs=f"data/processed/cbs_kwb_districts_{CBS_YEAR}.parquet",
        kv=f"data/processed/district_kv_consumption_{CBS_YEAR}.parquet",
        pbl="data/processed/pbl_startanalyse_districts_2026.parquet",
        muni="data/processed/cbs_outlook_municipal.parquet",
        anchors="data/processed/cbs_national_anchors.json",
    output:
        parquet=f"data/processed/district_outlooks_{CBS_YEAR}.parquet",
        qa_report=f"data/processed/qa_outlooks_{CBS_YEAR}.txt",
    params:
        years=config["outlooks"]["years"],
        lt_weight=config["outlooks"]["pbl_startanalyse"]["lt_booster_hp_weight"],
        trajectories=config["outlooks"]["trajectories"],
    script:
        "../scripts/build_district_outlooks.py"

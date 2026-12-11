rule extract_elaadnl:
    input:
        csv=config["elaadnl"]["raw_csv"]
    output:
        parquet="data/processed/elaadnl_districts.parquet"
    params:
        years=config["elaadnl"]["years"],
        scenarios=config["elaadnl"]["scenarios"],
        modalities=config["elaadnl"]["modalities"]
    script:
        "../scripts/extract_elaadnl.py"

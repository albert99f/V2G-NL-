KV_YEAR = config["kv"]["year"]
PC6_YEAR = config["kv"]["cbs_pc6_year"]
PC6_GEO_YEAR = config["kv"]["cbs_pc6_geo_year"]
IBIS_YEAR = config["industrial_estates"]["ibis_year"]
BBG_YEAR = config["greenhouses"]["year"]


rule fetch_cbs_pc6:
    output:
        raw_zip=f"data/raw/cbs_pc6_wijk_{PC6_YEAR}.zip",
        parquet=f"data/processed/cbs_pc6_wijk_{PC6_YEAR}.parquet",
    params:
        url=config["kv"]["cbs_pc6_url"],
        year=PC6_YEAR,
    script:
        "../scripts/fetch_cbs_pc6.py"


rule fetch_cbs_pc6_geo:
    output:
        raw_zip=f"data/raw/cbs_pc6_geo_{PC6_GEO_YEAR}.zip",
    params:
        url=config["kv"]["cbs_pc6_geo_url"],
        year=PC6_GEO_YEAR,
    script:
        "../scripts/fetch_cbs_pc6_geo.py"


rule build_pc6_ibis_lookup:
    input:
        raw_zip=f"data/raw/cbs_pc6_geo_{PC6_GEO_YEAR}.zip",
        ibis=f"data/raw/ibis_bedrijventerreinen_{IBIS_YEAR}.gpkg",
        greenhouses=f"data/raw/bbg_glastuinbouw_{BBG_YEAR}.gpkg",
    output:
        parquet=f"data/processed/pc6_ibis_flag_{PC6_GEO_YEAR}.parquet",
    params:
        year=PC6_GEO_YEAR,
    script:
        "../scripts/build_pc6_ibis_lookup.py"


rule fetch_kv_liander:
    output:
        csv=f"data/raw/kv/liander_kv_{KV_YEAR}.csv",
    params:
        url=config["kv"]["dso"]["liander"]["url"],
        label="Liander",
    script:
        "../scripts/fetch_kv_file.py"


rule fetch_kv_enexis:
    output:
        csv=f"data/raw/kv/enexis_kv_{KV_YEAR}.csv",
    params:
        url=config["kv"]["dso"]["enexis"]["url"],
        label="Enexis",
    script:
        "../scripts/fetch_kv_file.py"


rule fetch_kv_stedin:
    output:
        csv=f"data/raw/kv/stedin_kv_{KV_YEAR}.csv",
    params:
        url=config["kv"]["dso"]["stedin"]["url"],
        label="Stedin",
    script:
        "../scripts/fetch_kv_file.py"


rule fetch_kv_coteq:
    output:
        csv=f"data/raw/kv/coteq_kv_{KV_YEAR}.csv",
    params:
        url=config["kv"]["dso"]["coteq"]["url"],
        label="Coteq",
    script:
        "../scripts/fetch_kv_file.py"


rule fetch_kv_westland:
    output:
        csv=f"data/raw/kv/westland_kv_{KV_YEAR}.csv",
    params:
        url=config["kv"]["dso"]["westland"]["url"],
        label="Westland Infra",
    script:
        "../scripts/fetch_kv_file.py"


rule harmonise_kv_consumption:
    input:
        liander=f"data/raw/kv/liander_kv_{KV_YEAR}.csv",
        enexis=f"data/raw/kv/enexis_kv_{KV_YEAR}.csv",
        stedin=f"data/raw/kv/stedin_kv_{KV_YEAR}.csv",
        coteq=f"data/raw/kv/coteq_kv_{KV_YEAR}.csv",
        westland=f"data/raw/kv/westland_kv_{KV_YEAR}.csv",
        pc6=f"data/processed/cbs_pc6_wijk_{PC6_YEAR}.parquet",
        pc6_ibis=f"data/processed/pc6_ibis_flag_{PC6_GEO_YEAR}.parquet",
        cbs=f"data/processed/cbs_kwb_districts_{CBS_YEAR}.parquet",
        elaad="data/processed/elaadnl_districts.parquet",
    output:
        parquet=f"data/processed/district_kv_consumption_{CBS_YEAR}.parquet",
        qa_report=f"data/processed/qa_kv_consumption_{CBS_YEAR}.txt",
    params:
        cbs_year=CBS_YEAR,
        kv_year=KV_YEAR,
        default_ev_year=config["master"]["default_ev_year"],
        default_ev_scenario=config["master"]["default_ev_scenario"],
        default_ev_modality=config["master"]["default_ev_modality"],
    script:
        "../scripts/harmonise_kv_consumption.py"

rule fetch_dso_liander:
    output:
        gpkg="data/processed/dso/substations_liander.gpkg",
        meta="data/processed/dso/substations_liander.meta.json",
    params:
        feature_layer_url=config["dso"]["liander"]["feature_layer_url"],
        page_size=config["dso"]["liander"]["page_size"],
    script:
        "../scripts/fetch_dso_liander.py"


rule fetch_dso_enexis:
    output:
        gpkg="data/processed/dso/substations_enexis.gpkg",
        meta="data/processed/dso/substations_enexis.meta.json",
    params:
        wfs_url=config["dso"]["enexis"]["wfs_url"],
        layer_name=config["dso"]["enexis"]["layer_name"],
        audit_layers=config["dso"]["enexis"]["audit_layers"],
        allowed_omschrijving=config["dso"]["enexis"]["allowed_omschrijving"],
        allowed_status=config["dso"]["enexis"]["allowed_status"],
        page_size=config["dso"]["enexis"]["page_size"],
    script:
        "../scripts/fetch_dso_enexis.py"


rule fetch_dso_stedin:
    output:
        gpkg="data/processed/dso/substations_stedin.gpkg",
        meta="data/processed/dso/substations_stedin.meta.json",
    params:
        dso_key="stedin",
        dso_label="Stedin",
        sources=config["dso"]["stedin"]["sources"],
    script:
        "../scripts/fetch_dso_zip.py"


rule fetch_dso_coteq:
    output:
        gpkg="data/processed/dso/substations_coteq.gpkg",
        meta="data/processed/dso/substations_coteq.meta.json",
    params:
        dso_key="coteq",
        dso_label="Coteq",
        sources=config["dso"]["coteq"]["sources"],
    script:
        "../scripts/fetch_dso_zip.py"


rule fetch_dso_westland:
    output:
        gpkg="data/processed/dso/substations_westland.gpkg",
        meta="data/processed/dso/substations_westland.meta.json",
    params:
        dso_key="westland",
        dso_label="Westland Infra",
        sources=config["dso"]["westland"]["sources"],
    script:
        "../scripts/fetch_dso_zip.py"


IBIS_YEAR = config["industrial_estates"]["ibis_year"]
BBG_YEAR = config["greenhouses"]["year"]


rule fetch_industrial_estates:
    output:
        raw_zip=f"data/raw/ibis_bedrijventerreinen_{IBIS_YEAR}.zip",
        gpkg=f"data/raw/ibis_bedrijventerreinen_{IBIS_YEAR}.gpkg",
        meta=f"data/raw/ibis_bedrijventerreinen_{IBIS_YEAR}.meta.json",
    params:
        url=config["industrial_estates"]["ibis_url"],
        year=IBIS_YEAR,
    script:
        "../scripts/fetch_ibis_industrial.py"


rule fetch_greenhouses_bbg:
    output:
        gpkg=f"data/raw/bbg_glastuinbouw_{BBG_YEAR}.gpkg",
        meta=f"data/raw/bbg_glastuinbouw_{BBG_YEAR}.meta.json",
    params:
        url=config["greenhouses"]["ogc_url"],
        cql_filter=config["greenhouses"]["filter"],
        year=BBG_YEAR,
        page_size=config["greenhouses"]["page_size"],
    script:
        "../scripts/fetch_bbg_greenhouses.py"


rule spatial_join_substations:
    input:
        dso_gpkgs=[
            "data/processed/dso/substations_liander.gpkg",
            "data/processed/dso/substations_enexis.gpkg",
            "data/processed/dso/substations_stedin.gpkg",
            "data/processed/dso/substations_coteq.gpkg",
            "data/processed/dso/substations_westland.gpkg",
        ],
        dso_metas=[
            "data/processed/dso/substations_liander.meta.json",
            "data/processed/dso/substations_enexis.meta.json",
            "data/processed/dso/substations_stedin.meta.json",
            "data/processed/dso/substations_coteq.meta.json",
            "data/processed/dso/substations_westland.meta.json",
        ],
        industrial_estates=f"data/raw/ibis_bedrijventerreinen_{IBIS_YEAR}.gpkg",
        industrial_meta=f"data/raw/ibis_bedrijventerreinen_{IBIS_YEAR}.meta.json",
        greenhouses=f"data/raw/bbg_glastuinbouw_{BBG_YEAR}.gpkg",
        greenhouses_meta=f"data/raw/bbg_glastuinbouw_{BBG_YEAR}.meta.json",
        pdok=f"data/processed/pdok_wijken_{CBS_YEAR}.gpkg",
        cbs=f"data/processed/cbs_kwb_districts_{CBS_YEAR}.parquet",
        elaad="data/processed/elaadnl_districts.parquet",
        pc6_geo=f"data/raw/cbs_pc6_geo_{config['kv']['cbs_pc6_geo_year']}.zip",
    output:
        substations_gpkg="data/processed/dso_substations_nl.gpkg",
        district_counts=f"data/processed/district_substation_counts_{CBS_YEAR}.parquet",
        qa_report=f"data/processed/qa_dso_substations_{CBS_YEAR}.txt",
    params:
        nearest_fallback_max_m=config["dso"]["spatial_join"]["nearest_fallback_max_m"],
        cbs_year=CBS_YEAR,
    script:
        "../scripts/spatial_join_substations.py"

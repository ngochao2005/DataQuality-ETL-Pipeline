
import os

from dotenv import load_dotenv

load_dotenv()


raw_pipeline_env = os.getenv("PIPELINE_ENV")

if raw_pipeline_env is None:
    raise ValueError(
        "PIPELINE_ENV is required. Set it explicitly to TEST or PRODUCTION."
    )

PIPELINE_ENV = raw_pipeline_env.strip().upper()


ENVIRONMENTS = {
    "PRODUCTION": {
        "staging_schema": "staging",
        "etl_schema": "etl",
        "staging_view": "staging.vw_ProductionRawRetailTransactions",
        "dw_schema": "dw",
    },
    "TEST": {
        "staging_schema": "staging_test",
        "etl_schema": "etl_test",
        "staging_view": "staging_test.vw_TestRawRetailTransactions",
        "dw_schema": "dw_test",
    },
}


if PIPELINE_ENV not in ENVIRONMENTS:
    raise ValueError(
        f"Invalid PIPELINE_ENV: {PIPELINE_ENV}. "
        "Allowed values: PRODUCTION, TEST."
    )

if (
    PIPELINE_ENV == "PRODUCTION"
    and os.getenv("ALLOW_PRODUCTION", "").strip().upper() != "YES"
):
    raise ValueError(
        "PRODUCTION execution requires explicit opt-in. "
        "Set ALLOW_PRODUCTION=YES only for an authorized production run."
    )


CONFIG = ENVIRONMENTS[PIPELINE_ENV]

STAGING_SCHEMA = CONFIG["staging_schema"]
ETL_SCHEMA = CONFIG["etl_schema"]
STAGING_VIEW = CONFIG["staging_view"]
DW_SCHEMA = CONFIG["dw_schema"]


print(f"Pipeline environment: {PIPELINE_ENV}")
print(f"Staging source: {STAGING_VIEW}")
print(f"Data Warehouse schema: {DW_SCHEMA}")
print(f"ETL schema: {ETL_SCHEMA}")

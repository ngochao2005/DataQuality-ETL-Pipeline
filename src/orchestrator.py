
import logging
from uuid import uuid4

from sqlalchemy import text

from src.config import PIPELINE_ENV, ETL_SCHEMA
from src.database import engine

from src.ingest_to_staging import main as run_ingestion
from src.validate_data_quality import run_validation
from src.validate_data_quality_warnings import run_warning_validation
from src.detect_duplicates import run_duplicate_detection
from src.detect_business_exceptions import run_business_exception_detection
from src.load_dimensions_incremental import load_dimensions_incremental
from src.load_fact_incremental import load_incremental_fact


# ============================================================
# CONFIGURATION
# ============================================================

PIPELINE_NAME = "OnlineRetail_EndToEnd_Pipeline"
ETL_LOG_TABLE = f"{ETL_SCHEMA}.ETLExecutionLog"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)


# ============================================================
# ETL RUN LIFECYCLE
# ============================================================

def create_etl_run(etl_run_id: str) -> None:
    """Create one RUNNING record owned by the orchestrator."""

    with engine.begin() as connection:
        connection.execute(
            text(f"""
                INSERT INTO {ETL_LOG_TABLE}
                (
                    ETLRunID,
                    PipelineName,
                    StartTime,
                    RunStatus
                )
                VALUES
                (
                    :etl_run_id,
                    :pipeline_name,
                    SYSUTCDATETIME(),
                    'RUNNING'
                )
            """),
            {
                "etl_run_id": etl_run_id,
                "pipeline_name": PIPELINE_NAME,
            },
        )


def finalize_etl_run(
    etl_run_id: str,
    status: str,
    source_count: int = 0,
    loaded_count: int = 0,
    rejected_count: int = 0,
    error_message: str | None = None,
) -> None:
    """Finalize the ETL Run in one centralized location."""

    allowed_statuses = {
        "SUCCESS",
        "PARTIAL_SUCCESS",
        "FAILED",
    }

    if status not in allowed_statuses:
        raise ValueError(f"Invalid ETL status: {status}")

    with engine.begin() as connection:
        result = connection.execute(
            text(f"""
                UPDATE {ETL_LOG_TABLE}
                SET
                    EndTime = SYSUTCDATETIME(),
                    RunStatus = :status,
                    SourceRecordCount = :source_count,
                    LoadedRecordCount = :loaded_count,
                    RejectedRecordCount = :rejected_count,
                    ErrorMessage = :error_message
                WHERE ETLRunID = :etl_run_id
                  AND RunStatus = 'RUNNING'
            """),
            {
                "etl_run_id": etl_run_id,
                "status": status,
                "source_count": source_count,
                "loaded_count": loaded_count,
                "rejected_count": rejected_count,
                "error_message": error_message,
            },
        )

        if result.rowcount != 1:
            raise RuntimeError(
                "Could not finalize ETL Run. "
                f"ETLRunID={etl_run_id}"
            )


# ============================================================
# PIPELINE ORCHESTRATION
# ============================================================

def run_pipeline() -> dict:
    """
    Execute the complete ETL pipeline.

    Initial development version:
    TEST environment only.
    """

    if PIPELINE_ENV != "TEST":
        raise RuntimeError(
            "Orchestrator development version only supports TEST. "
            "Set PIPELINE_ENV=TEST before execution."
        )

    etl_run_id = str(uuid4())

    summary = {
        "etl_run_id": etl_run_id,
        "environment": PIPELINE_ENV,
        "status": "RUNNING",
        "ingestion": None,
        "critical_validation": None,
        "warning_validation": None,
        "duplicates": None,
        "business_exceptions": None,
        "dimensions": None,
        "fact": None,
    }

    source_count = 0
    loaded_count = 0
    rejected_count = 0
    final_status = "FAILED"
    error_message = None

    logging.info("=" * 70)
    logging.info("STARTING ETL PIPELINE")
    logging.info("Environment: %s", PIPELINE_ENV)
    logging.info("ETL Run ID: %s", etl_run_id)
    logging.info("=" * 70)

    # Create the ETL Run before executing any processing module.
    create_etl_run(etl_run_id)

    try:
        # ----------------------------------------------------
        # STEP 1: INGESTION
        # ----------------------------------------------------

        logging.info("[1/7] Starting source ingestion...")

        ingestion = run_ingestion(etl_run_id)
        summary["ingestion"] = ingestion

        source_count = ingestion["source_count"]
        loaded_count = ingestion["loaded_count"]

        logging.info(
            "Ingestion: discovered=%s, successful=%s, "
            "skipped=%s, failed=%s, loaded=%s",
            ingestion["discovered"],
            ingestion["successful"],
            ingestion["skipped"],
            ingestion["failed"],
            ingestion["loaded_count"],
        )

        # No newly ingested records: skip downstream processing.
        if ingestion["loaded_count"] == 0:
            if ingestion["failed"] > 0:
                final_status = "FAILED"
                error_message = (
                    "All newly discovered source files failed ingestion."
                )
            else:
                # No new files, or all files were already loaded.
                final_status = "SUCCESS"

            return summary

        # ----------------------------------------------------
        # STEP 2: CRITICAL DATA QUALITY VALIDATION
        # ----------------------------------------------------

        logging.info("[2/7] Running critical data quality validation...")

        critical = run_validation(etl_run_id)
        summary["critical_validation"] = critical

        # ----------------------------------------------------
        # STEP 3: WARNING VALIDATION
        # ----------------------------------------------------

        logging.info("[3/7] Running warning validation...")

        warnings = run_warning_validation(etl_run_id)
        summary["warning_validation"] = warnings

        # ----------------------------------------------------
        # STEP 4: DUPLICATE DETECTION
        # ----------------------------------------------------

        logging.info("[4/7] Running duplicate detection...")

        duplicates = run_duplicate_detection(etl_run_id)
        summary["duplicates"] = duplicates

        # ----------------------------------------------------
        # STEP 5: BUSINESS EXCEPTION DETECTION
        # ----------------------------------------------------

        logging.info("[5/7] Running business exception detection...")

        exceptions = run_business_exception_detection(etl_run_id)
        summary["business_exceptions"] = exceptions

        # ----------------------------------------------------
        # STEP 6: DIMENSION LOAD
        # ----------------------------------------------------

        logging.info("[6/7] Loading dimensions...")

        dimensions = load_dimensions_incremental(etl_run_id)
        summary["dimensions"] = dimensions

        # ----------------------------------------------------
        # STEP 7: FACT LOAD
        # ----------------------------------------------------

        logging.info("[7/7] Loading fact table...")

        fact = load_incremental_fact(etl_run_id)
        summary["fact"] = fact

        fact_loaded_count = fact["loaded_count"]
        rejected_count = fact["rejected_count"]

        # ----------------------------------------------------
        # FINAL STATUS CLASSIFICATION
        # ----------------------------------------------------

        has_ingestion_failures = ingestion["failed"] > 0

        if fact["status"] == "FAILED":
            final_status = "FAILED"

        elif (
            fact["status"] == "PARTIAL_SUCCESS"
            or has_ingestion_failures
            or critical["status"] != "SUCCESS"
            or warnings["status"] != "SUCCESS"
            or duplicates["status"] != "SUCCESS"
            or exceptions["status"] != "SUCCESS"
            or dimensions["status"] != "SUCCESS"
        ):
            final_status = "PARTIAL_SUCCESS"

        else:
            final_status = "SUCCESS"

    except Exception as error:
        error_message = str(error)[:4000]

        logging.exception(
            "ETL pipeline failed. ETLRunID=%s",
            etl_run_id,
        )

        final_status = "FAILED"

    finally:
        # ----------------------------------------------------
        # CENTRALIZED ETL LOG UPDATE
        # ----------------------------------------------------

        summary["status"] = final_status
        

        try:
            finalize_etl_run(
                etl_run_id=etl_run_id,
                status=final_status,
                source_count=source_count,
                loaded_count=loaded_count,
                rejected_count=rejected_count,
                error_message=error_message,
            )

        except Exception:
            logging.exception(
                "Failed to finalize ETL Run: %s",
                etl_run_id,
            )
            raise

    logging.info("=" * 70)
    logging.info("ETL PIPELINE FINISHED")
    logging.info("ETL Run ID: %s", etl_run_id)
    logging.info("Final status: %s", final_status)
    logging.info("Source records: %s", source_count)
    logging.info("Staging records loaded: %s", loaded_count)
    logging.info("Fact records loaded: %s", fact_loaded_count if summary["fact"] else 0)
    logging.info("Rejected records: %s", rejected_count)
    logging.info("=" * 70)

    return summary


# ============================================================
# CLI ENTRY POINT
# ============================================================

if __name__ == "__main__":
    run_pipeline()

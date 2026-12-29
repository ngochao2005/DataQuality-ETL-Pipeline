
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
PROCESSING_STEP_STATUSES = {
    "SUCCESS",
    "PARTIAL_SUCCESS",
    "FAILED",
}


class PipelineStepFailed(RuntimeError):
    """A processing step returned the explicit FAILED status."""

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)


def _require_supported_step_status(
    step_name: str,
    result: dict,
    *,
    allow_no_new_data: bool = False,
) -> str:
    """Validate a step result and stop dependent work on failure."""

    status = result.get("status")
    allowed_statuses = set(PROCESSING_STEP_STATUSES)
    if allow_no_new_data:
        allowed_statuses.add("NO_NEW_DATA")

    if status not in allowed_statuses:
        raise RuntimeError(
            f"Pipeline step '{step_name}' returned an unsupported status: "
            f"{status!r}"
        )

    if status == "FAILED":
        raise PipelineStepFailed(
            f"Pipeline step '{step_name}' reported FAILED."
        )

    return status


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

def run_pipeline(*, raise_on_error: bool = False) -> dict:
    """
    Execute the complete ETL pipeline.

    Execute against the environment selected by src.config.

    PRODUCTION is available only after src.config accepts the explicit
    ALLOW_PRODUCTION=YES opt-in. Reprocessing remains a separate TEST-only
    workflow and is not invoked by this pipeline.
    """

    etl_run_id = str(uuid4())

    summary = {
        "etl_run_id": etl_run_id,
        "environment": PIPELINE_ENV,
        "status": "RUNNING",
        "outcome": None,
        "error_message": None,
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
    fact_loaded_count = 0
    final_status = "FAILED"
    run_outcome = "FAILED"
    error_message = None
    caught_error = None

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
                    "No source rows were loaded and one or more source "
                    "files failed ingestion."
                )
                run_outcome = "INGESTION_FAILED"
            else:
                # No new files, or every selected file was already loaded.
                final_status = "SUCCESS"
                run_outcome = "NO_NEW_DATA"

            return summary

        # ----------------------------------------------------
        # STEP 2: CRITICAL DATA QUALITY VALIDATION
        # ----------------------------------------------------

        logging.info("[2/7] Running critical data quality validation...")

        critical = run_validation(etl_run_id)
        summary["critical_validation"] = critical
        _require_supported_step_status("critical_validation", critical)

        # ----------------------------------------------------
        # STEP 3: WARNING VALIDATION
        # ----------------------------------------------------

        logging.info("[3/7] Running warning validation...")

        warnings = run_warning_validation(etl_run_id)
        summary["warning_validation"] = warnings
        _require_supported_step_status("warning_validation", warnings)

        # ----------------------------------------------------
        # STEP 4: DUPLICATE DETECTION
        # ----------------------------------------------------

        logging.info("[4/7] Running duplicate detection...")

        duplicates = run_duplicate_detection(etl_run_id)
        summary["duplicates"] = duplicates
        _require_supported_step_status("duplicates", duplicates)

        # ----------------------------------------------------
        # STEP 5: BUSINESS EXCEPTION DETECTION
        # ----------------------------------------------------

        logging.info("[5/7] Running business exception detection...")

        exceptions = run_business_exception_detection(etl_run_id)
        summary["business_exceptions"] = exceptions
        _require_supported_step_status("business_exceptions", exceptions)

        # ----------------------------------------------------
        # STEP 6: DIMENSION LOAD
        # ----------------------------------------------------

        logging.info("[6/7] Loading dimensions...")

        dimensions = load_dimensions_incremental(etl_run_id)
        summary["dimensions"] = dimensions
        _require_supported_step_status("dimensions", dimensions)

        # ----------------------------------------------------
        # STEP 7: FACT LOAD
        # ----------------------------------------------------

        logging.info("[7/7] Loading fact table...")

        fact = load_incremental_fact(etl_run_id)
        summary["fact"] = fact
        fact_loaded_count = fact.get("loaded_count", 0)
        rejected_count = fact.get("rejected_count", 0)
        _require_supported_step_status(
            "fact",
            fact,
            allow_no_new_data=True,
        )

        # ----------------------------------------------------
        # FINAL STATUS CLASSIFICATION
        # ----------------------------------------------------

        step_statuses = {
            "critical_validation": critical["status"],
            "warning_validation": warnings["status"],
            "duplicates": duplicates["status"],
            "business_exceptions": exceptions["status"],
            "dimensions": dimensions["status"],
            "fact": fact["status"],
        }
        failed_steps = [
            name
            for name, status in step_statuses.items()
            if status == "FAILED"
        ]
        partial_steps = [
            name
            for name, status in step_statuses.items()
            if status == "PARTIAL_SUCCESS"
        ]

        if failed_steps:
            final_status = "FAILED"
            run_outcome = "STEP_FAILED"
            error_message = (
                "Pipeline step(s) reported FAILED: "
                + ", ".join(failed_steps)
            )

        elif (
            partial_steps
            or ingestion["failed"] > 0
        ):
            final_status = "PARTIAL_SUCCESS"
            run_outcome = "PARTIAL_RESULTS"

        elif fact["status"] == "NO_NEW_DATA":
            final_status = "SUCCESS"
            run_outcome = "NO_NEW_DATA"

        else:
            final_status = "SUCCESS"
            run_outcome = "COMPLETED"

    except Exception as error:
        caught_error = error
        error_message = str(error)[:4000]

        logging.exception(
            "ETL pipeline failed. ETLRunID=%s",
            etl_run_id,
        )

        final_status = "FAILED"
        run_outcome = (
            "STEP_FAILED"
            if isinstance(error, PipelineStepFailed)
            else "FAILED"
        )

    finally:
        # ----------------------------------------------------
        # CENTRALIZED ETL LOG UPDATE
        # ----------------------------------------------------

        summary["status"] = final_status
        summary["outcome"] = run_outcome
        summary["error_message"] = error_message

        try:
            finalize_etl_run(
                etl_run_id=etl_run_id,
                status=final_status,
                source_count=source_count,
                loaded_count=loaded_count,
                rejected_count=rejected_count,
                error_message=error_message,
            )

        except Exception as finalization_error:
            logging.exception(
                "Failed to finalize ETL Run: %s",
                etl_run_id,
            )
            summary["finalization_error"] = str(finalization_error)[:4000]
            if caught_error is None:
                raise

    # Library callers keep the established summary contract. The CLI opts in
    # to re-raising the original step exception after the FAILED run is saved.
    if raise_on_error and caught_error is not None:
        raise caught_error

    logging.info("=" * 70)
    logging.info("ETL PIPELINE FINISHED")
    logging.info("ETL Run ID: %s", etl_run_id)
    logging.info("Final status: %s", final_status)
    logging.info("Outcome: %s", run_outcome)
    logging.info("Source records: %s", source_count)
    logging.info("Staging records loaded: %s", loaded_count)
    logging.info("Fact records loaded: %s", fact_loaded_count if summary["fact"] else 0)
    logging.info("Rejected records: %s", rejected_count)
    logging.info("=" * 70)

    return summary


# ============================================================
# CLI ENTRY POINT
# ============================================================

def main() -> int:
    """Return a process status while preserving detailed step failures."""

    summary = run_pipeline(raise_on_error=True)
    return 1 if summary["status"] == "FAILED" else 0


if __name__ == "__main__":
    raise SystemExit(main())

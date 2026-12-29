import os
import uuid

import pytest
from sqlalchemy import text

from src.config import PIPELINE_ENV
from src.database import engine
from src.detect_duplicates import run_duplicate_detection
from src.load_dimensions_incremental import load_dimensions_incremental
from src.load_fact_incremental import load_incremental_fact


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Integration tests are disabled.",
)


@pytest.fixture
def idempotency_results(
    integration_run_id,
    synthetic_invoice_prefix,
    cleanup_owned_test_rows,
    create_test_run,
    create_test_source_file,
    insert_test_staging_rows,
):
    assert PIPELINE_ENV == "TEST"
    assert os.getenv("ALLOW_PRODUCTION", "NO").upper() != "YES"

    first_run_id = integration_run_id
    second_run_id = str(uuid.uuid4())

    create_test_run(
        first_run_id,
        on_created=cleanup_owned_test_rows["register_run"],
    )
    source_file_id = create_test_source_file(
        first_run_id,
        f"{synthetic_invoice_prefix}_idempotency.xlsx",
        on_created=cleanup_owned_test_rows["register_source_ids"],
    )
    raw_ids = insert_test_staging_rows(
        first_run_id,
        source_file_id,
        [
            {
                "invoice": f"{synthetic_invoice_prefix}_IDEMPOTENT",
                "stock_code": "VAL_STOCK_IDEMPOTENT",
                "description": "Synthetic idempotency product",
                "quantity": "2",
                "invoice_date": "2026-01-11 10:00:00",
                "price": "8.25",
                "customer_id": "VAL_CUSTOMER_IDEMPOTENT",
                "country": "Synthetic Validation Country",
            },
            {
                "invoice": f"{synthetic_invoice_prefix}_REJECT",
                "stock_code": "VAL_STOCK_REJECT",
                "description": "Synthetic rejected idempotency",
                "quantity": "ABC",
                "invoice_date": "2026-01-11 11:00:00",
                "price": "4.0",
                "customer_id": "VAL_CUSTOMER_REJECT",
                "country": "Synthetic Validation Country",
            },
            {
                "invoice": f"{synthetic_invoice_prefix}_IDEMPOTENT",
                "stock_code": "VAL_STOCK_IDEMPOTENT",
                "description": "Synthetic idempotency product",
                "quantity": "2",
                "invoice_date": "2026-01-11 10:00:00",
                "price": "8.25",
                "customer_id": "VAL_CUSTOMER_IDEMPOTENT",
                "country": "Synthetic Validation Country",
            },
        ],
    )
    cleanup_owned_test_rows["register_raw_ids"](*raw_ids)

    load_dimensions_incremental(
        first_run_id,
        source_run_id=first_run_id,
    )
    run_duplicate_detection(first_run_id)
    first_summary = load_incremental_fact(first_run_id)

    create_test_run(
        second_run_id,
        on_created=cleanup_owned_test_rows["register_run"],
    )
    second_summary = load_incremental_fact(second_run_id)
    second_run_status = (
        "SUCCESS"
        if second_summary["status"] == "NO_NEW_DATA"
        else second_summary["status"]
    )

    with engine.begin() as connection:
        connection.execute(
            text("""
                UPDATE etl_test.ETLExecutionLog
                SET
                    EndTime = SYSUTCDATETIME(),
                    RunStatus = :status,
                    SourceRecordCount = 0,
                    LoadedRecordCount = 0,
                    RejectedRecordCount = 0
                WHERE ETLRunID = :run_id
            """),
            {
                "status": second_run_status,
                "run_id": second_run_id,
            },
        )
        connection.execute(
            text("""
                UPDATE etl_test.ETLExecutionLog
                SET
                    EndTime = SYSUTCDATETIME(),
                    RunStatus = :status,
                    SourceRecordCount = 2,
                    LoadedRecordCount = :loaded_count,
                    RejectedRecordCount = :rejected_count
                WHERE ETLRunID = :run_id
            """),
            {
                "status": first_summary["status"],
                "loaded_count": first_summary["loaded_count"],
                "rejected_count": first_summary["rejected_count"],
                "run_id": first_run_id,
            },
        )

    with engine.connect() as connection:
        fact_count = connection.execute(
            text("""
                SELECT COUNT_BIG(*)
                FROM dw_test.FactRetailTransactions
                WHERE ETLRunID = :run_id
            """),
            {"run_id": first_run_id},
        ).scalar_one()

        duplicate_count = connection.execute(
            text("""
                SELECT COUNT_BIG(*)
                FROM etl_test.ETLDuplicateRecords
                WHERE ETLRunID = :run_id
            """),
            {"run_id": first_run_id},
        ).scalar_one()

        reject_count = connection.execute(
            text("""
                SELECT COUNT_BIG(*)
                FROM etl_test.ETLRejectRecords
                WHERE ETLRunID = :run_id
            """),
            {"run_id": first_run_id},
        ).scalar_one()

        second_run = connection.execute(
            text("""
                SELECT
                    RunStatus,
                    SourceRecordCount,
                    LoadedRecordCount,
                    RejectedRecordCount
                FROM etl_test.ETLExecutionLog
                WHERE ETLRunID = :run_id
            """),
            {"run_id": second_run_id},
        ).mappings().one()

    return {
        "raw_ids": raw_ids,
        "fact_count": fact_count,
        "reject_count": reject_count,
        "duplicate_count": duplicate_count,
        "second_summary": second_summary,
        "second_run": second_run,
    }


def test_valid_record_is_not_loaded_twice(idempotency_results):
    assert idempotency_results["fact_count"] == 1


def test_rejected_record_is_not_quarantined_twice(idempotency_results):
    assert idempotency_results["reject_count"] == 1


def test_business_duplicate_remains_excluded(idempotency_results):
    assert idempotency_results["duplicate_count"] == 1


def test_second_incremental_run_is_successful_noop(idempotency_results):
    second_summary = idempotency_results["second_summary"]
    run = idempotency_results["second_run"]

    assert second_summary["status"] == "NO_NEW_DATA"
    assert second_summary["outcome"] == "NO_CANDIDATES"
    assert run["RunStatus"] == "SUCCESS"
    assert run["SourceRecordCount"] == 0
    assert run["LoadedRecordCount"] == 0
    assert run["RejectedRecordCount"] == 0

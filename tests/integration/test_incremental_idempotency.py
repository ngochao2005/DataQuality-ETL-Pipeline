
import os
import pytest
from sqlalchemy import text

from src.config import PIPELINE_ENV
from src.database import engine


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Integration tests are disabled.",
)


SECOND_RUN_ID = "9900879d-0b66-48fb-bc4f-f238616b2f3c"


@pytest.fixture(scope="module")
def idempotency_results():
    assert PIPELINE_ENV == "TEST", (
        "Integration tests must run in TEST environment."
    )

    with engine.connect() as connection:
        # Record 6 must exist exactly once in Fact.
        fact_count = connection.execute(
            text("""
                SELECT COUNT_BIG(*)
                FROM dw_test.FactRetailTransactions
                WHERE RawRecordID = 6
            """)
        ).scalar_one()

        # Record 7 must exist exactly once in Reject.
        reject_count = connection.execute(
            text("""
                SELECT COUNT_BIG(*)
                FROM etl_test.ETLRejectRecords
                WHERE RawRecordID = 7
            """)
        ).scalar_one()

        # Record 8 is a business duplicate and must not be loaded.
        duplicate_count = connection.execute(
            text("""
                SELECT COUNT_BIG(*)
                FROM dw_test.FactRetailTransactions
                WHERE RawRecordID = 8
            """)
        ).scalar_one()

        # The second incremental run must be a successful no-op.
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
            {"run_id": SECOND_RUN_ID},
        ).mappings().one()

    return {
        "fact_count": fact_count,
        "reject_count": reject_count,
        "duplicate_count": duplicate_count,
        "second_run": second_run,
    }


def test_valid_record_is_not_loaded_twice(idempotency_results):
    assert idempotency_results["fact_count"] == 1


def test_rejected_record_is_not_quarantined_twice(idempotency_results):
    assert idempotency_results["reject_count"] == 1


def test_business_duplicate_remains_excluded(idempotency_results):
    assert idempotency_results["duplicate_count"] == 0


def test_second_incremental_run_is_successful_noop(idempotency_results):
    run = idempotency_results["second_run"]

    assert run["RunStatus"] == "SUCCESS"
    assert run["SourceRecordCount"] == 0
    assert run["LoadedRecordCount"] == 0
    assert run["RejectedRecordCount"] == 0

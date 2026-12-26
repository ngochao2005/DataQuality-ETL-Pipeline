
import os
import pytest
from sqlalchemy import text

from src.config import PIPELINE_ENV
from src.database import engine


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Integration tests are disabled.",
)


ETL_RUN_ID = "15e2aa4b-9766-4d74-bbfe-362673c5c08b"


@pytest.fixture(scope="module")
def incremental_results():
    assert PIPELINE_ENV == "TEST", (
        "Integration tests must run in TEST environment."
    )

    with engine.connect() as connection:
        fact = connection.execute(
            text("""
                SELECT
                    RawRecordID,
                    InvoiceNumber,
                    Quantity,
                    UnitPrice,
                    LineAmount,
                    TransactionType
                FROM dw_test.FactRetailTransactions
                WHERE RawRecordID = 6
            """)
        ).mappings().all()

        rejects = connection.execute(
            text("""
                SELECT
                    RawRecordID,
                    PrimaryRuleCode,
                    RejectStatus,
                    ETLRunID
                FROM etl_test.ETLRejectRecords
                WHERE ETLRunID = :run_id
                  AND RawRecordID = 7
            """),
            {"run_id": ETL_RUN_ID},
        ).mappings().all()

        duplicate = connection.execute(
            text("""
                SELECT COUNT_BIG(*)
                FROM dw_test.FactRetailTransactions
                WHERE RawRecordID = 8
            """)
        ).scalar_one()

        log = connection.execute(
            text("""
                SELECT
                    RunStatus,
                    SourceRecordCount,
                    LoadedRecordCount,
                    RejectedRecordCount
                FROM etl_test.ETLExecutionLog
                WHERE ETLRunID = :run_id
            """),
            {"run_id": ETL_RUN_ID},
        ).mappings().one()

    return {
        "fact": fact,
        "rejects": rejects,
        "duplicate_count": duplicate,
        "log": log,
    }


def test_valid_record_was_loaded(incremental_results):
    fact = incremental_results["fact"]

    assert len(fact) == 1
    assert fact[0]["InvoiceNumber"] == "PYTEST_NEW_001"
    assert fact[0]["Quantity"] == 3
    assert float(fact[0]["UnitPrice"]) == pytest.approx(12.5)
    assert float(fact[0]["LineAmount"]) == pytest.approx(37.5)
    assert fact[0]["TransactionType"] == "NORMAL_TRANSACTION"


def test_invalid_record_was_quarantined(incremental_results):
    rejects = incremental_results["rejects"]

    assert len(rejects) == 1
    assert rejects[0]["RawRecordID"] == 7
    assert rejects[0]["PrimaryRuleCode"] == "DQ004"
    assert rejects[0]["RejectStatus"] == "NEW"


def test_business_duplicate_was_not_loaded(incremental_results):
    assert incremental_results["duplicate_count"] == 0


def test_incremental_etl_run_summary(incremental_results):
    log = incremental_results["log"]

    assert log["RunStatus"] == "PARTIAL_SUCCESS"
    assert log["SourceRecordCount"] == 2
    assert log["LoadedRecordCount"] == 1
    assert log["RejectedRecordCount"] == 1

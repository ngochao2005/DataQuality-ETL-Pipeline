
import os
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
def incremental_results(
    integration_run_id,
    synthetic_invoice_prefix,
    cleanup_owned_test_rows,
    create_test_run,
    create_test_source_file,
    insert_test_staging_rows,
):
    assert PIPELINE_ENV == "TEST"
    assert os.getenv("ALLOW_PRODUCTION", "NO").upper() != "YES"

    run_id = integration_run_id
    create_test_run(run_id, on_created=cleanup_owned_test_rows["register_run"])
    source_file_id = create_test_source_file(
        run_id,
        f"{synthetic_invoice_prefix}.xlsx",
        on_created=cleanup_owned_test_rows["register_source_ids"],
    )

    rows = [
        {
            "invoice": synthetic_invoice_prefix,
            "stock_code": "VAL_STOCK_001",
            "description": "Synthetic validation product",
            "quantity": "3",
            "invoice_date": "2026-01-10 10:00:00",
            "price": "12.5",
            "customer_id": "VAL_CUSTOMER_001",
            "country": "Synthetic Validation Country",
        },
        {
            "invoice": f"{synthetic_invoice_prefix}_INVALID",
            "stock_code": "VAL_STOCK_002",
            "description": "Synthetic invalid quantity",
            "quantity": "ABC",
            "invoice_date": "2026-01-10 11:00:00",
            "price": "5.0",
            "customer_id": "VAL_CUSTOMER_002",
            "country": "Synthetic Validation Country",
        },
        {
            "invoice": f"{synthetic_invoice_prefix}_NEGATIVE_PRICE",
            "stock_code": "VAL_STOCK_NEGATIVE_PRICE",
            "description": "Synthetic negative price",
            "quantity": "1",
            "invoice_date": "2026-01-10 11:30:00",
            "price": "-2.50",
            "customer_id": "VAL_CUSTOMER_NEGATIVE_PRICE",
            "country": "Synthetic Validation Country",
        },
        {
            "invoice": synthetic_invoice_prefix,
            "stock_code": "VAL_STOCK_001",
            "description": "Synthetic validation product",
            "quantity": "3",
            "invoice_date": "2026-01-10 10:00:00",
            "price": "12.5",
            "customer_id": "VAL_CUSTOMER_001",
            "country": "Synthetic Validation Country",
        },
    ]
    raw_ids = insert_test_staging_rows(
        run_id,
        source_file_id,
        rows,
    )
    cleanup_owned_test_rows["register_raw_ids"](*raw_ids)

    run_duplicate_detection(run_id)
    load_dimensions_incremental(run_id, source_run_id=run_id)
    fact_summary = load_incremental_fact(run_id)

    with engine.begin() as connection:
        connection.execute(
            text("""
                UPDATE etl_test.ETLExecutionLog
                SET
                    EndTime = SYSUTCDATETIME(),
                    RunStatus = :status,
                    SourceRecordCount = :source_count,
                    LoadedRecordCount = :loaded_count,
                    RejectedRecordCount = :rejected_count
                WHERE ETLRunID = :run_id
            """),
            {
                "status": fact_summary["status"],
                "source_count": 4,
                "loaded_count": fact_summary["loaded_count"],
                "rejected_count": fact_summary["rejected_count"],
                "run_id": run_id,
            },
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
                WHERE ETLRunID = :run_id
            """),
            {"run_id": run_id},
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
            """),
            {"run_id": run_id},
        ).mappings().all()

        duplicate_raw_ids = connection.execute(
            text("""
                SELECT RawRecordID
                FROM etl_test.ETLDuplicateRecords
                WHERE ETLRunID = :run_id
            """),
            {"run_id": run_id},
        ).scalars().all()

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
            {"run_id": run_id},
        ).mappings().one()

    return {
        "run_id": run_id,
        "raw_ids": raw_ids,
        "fact": fact,
        "rejects": rejects,
        "duplicate_raw_ids": set(duplicate_raw_ids),
        "duplicate_count": len(duplicate_raw_ids),
        "log": log,
        "invoice": synthetic_invoice_prefix,
    }


def test_valid_record_was_loaded(incremental_results):
    fact = incremental_results["fact"]

    assert len(fact) == 1
    assert fact[0]["InvoiceNumber"] == incremental_results["invoice"]
    assert fact[0]["Quantity"] == 3
    assert float(fact[0]["UnitPrice"]) == pytest.approx(12.5)
    assert float(fact[0]["LineAmount"]) == pytest.approx(37.5)
    assert fact[0]["TransactionType"] == "NORMAL_TRANSACTION"


def test_invalid_record_was_quarantined(incremental_results):
    rejects = incremental_results["rejects"]

    quantity_reject = next(row for row in rejects if row["PrimaryRuleCode"] == "DQ004")
    assert quantity_reject["RawRecordID"] in incremental_results["raw_ids"]
    assert quantity_reject["RejectStatus"] == "NEW"


def test_negative_price_is_quarantined_with_dq011_evidence(incremental_results):
    negative_reject = next(
        row for row in incremental_results["rejects"]
        if row["PrimaryRuleCode"] == "DQ011"
    )
    assert negative_reject["RawRecordID"] in incremental_results["raw_ids"]
    assert negative_reject["RejectStatus"] == "NEW"


def test_business_duplicate_was_not_loaded(incremental_results):
    assert incremental_results["duplicate_count"] >= 1
    fact_raw_ids = {row["RawRecordID"] for row in incremental_results["fact"]}
    reject_raw_ids = {row["RawRecordID"] for row in incremental_results["rejects"]}
    assert fact_raw_ids.isdisjoint(incremental_results["duplicate_raw_ids"])
    assert reject_raw_ids.isdisjoint(incremental_results["duplicate_raw_ids"])


def test_incremental_etl_run_summary(incremental_results):
    log = incremental_results["log"]

    assert log["RunStatus"] == "PARTIAL_SUCCESS"
    assert log["SourceRecordCount"] == 4
    assert log["LoadedRecordCount"] == 1
    assert log["RejectedRecordCount"] == 2

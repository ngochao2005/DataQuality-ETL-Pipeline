import os

import pytest
from sqlalchemy import text

from src.config import PIPELINE_ENV
from src.database import engine
from src.detect_duplicates import run_duplicate_detection
from src.load_dimensions_incremental import load_dimensions_incremental
from src.reprocess_rejected_records import reprocess_rejected_records
from src.reject_corrections import (
    approve_correction,
    create_correction,
    transition_reject_status,
)


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Integration tests are disabled.",
)


@pytest.fixture
def reprocessing_results(
    monkeypatch,
    integration_run_id,
    synthetic_invoice_prefix,
    cleanup_owned_test_rows,
    create_test_run,
    create_test_source_file,
    insert_test_staging_rows,
):
    assert PIPELINE_ENV == "TEST"
    assert os.getenv("ALLOW_PRODUCTION", "NO").upper() != "YES"
    monkeypatch.setenv("TEST_OPERATOR_ID", "synthetic-test-approver")

    source_run_id = integration_run_id
    create_test_run(
        source_run_id,
        on_created=cleanup_owned_test_rows["register_run"],
    )
    source_file_id = create_test_source_file(
        source_run_id,
        f"{synthetic_invoice_prefix}_reprocessing.xlsx",
        on_created=cleanup_owned_test_rows["register_source_ids"],
    )
    raw_ids = insert_test_staging_rows(
        source_run_id,
        source_file_id,
        [
            {
                "invoice": f"{synthetic_invoice_prefix}_REPROCESS_1",
                "stock_code": "VAL_STOCK_REPROCESS",
                "description": "Synthetic reprocessing product",
                "quantity": "ABC",
                "invoice_date": "2026-01-12 10:00:00",
                "price": "5.0",
                "customer_id": "VAL_CUSTOMER_REPROCESS",
                "country": "Synthetic Validation Country",
            },
        ],
    )
    cleanup_owned_test_rows["register_raw_ids"](*raw_ids)

    # Fact reprocessing requires the original source run's DQ012 completion
    # marker so duplicate excess records cannot be promoted into Fact.
    run_duplicate_detection(source_run_id)

    unrelated_run_id = str(__import__("uuid").uuid4())
    create_test_run(
        unrelated_run_id,
        on_created=cleanup_owned_test_rows["register_run"],
    )

    with engine.begin() as connection:
        reject_id = connection.execute(
            text("""
                INSERT INTO etl_test.ETLRejectRecords
                (
                    ETLRunID,
                    RawRecordID,
                    PrimaryRuleCode,
                    RejectionReason,
                    RejectStatus
                )
                OUTPUT INSERTED.RejectRecordID
                VALUES
                (
                    :run_id,
                    :raw_id,
                    'DQ004',
                    'Synthetic invalid quantity',
                    'NEW'
                )
            """),
            {
                "run_id": source_run_id,
                "raw_id": raw_ids[0],
            },
        ).scalar_one()

        unrelated_reject_id = connection.execute(
            text("""
                INSERT INTO etl_test.ETLRejectRecords
                (
                    ETLRunID,
                    RawRecordID,
                    PrimaryRuleCode,
                    RejectionReason,
                    RejectStatus
                )
                OUTPUT INSERTED.RejectRecordID
                VALUES
                (
                    :run_id,
                    :raw_id,
                    'DQ004',
                    'Synthetic unrelated READY reject',
                    'READY_FOR_REPROCESS'
                )
            """),
            {"run_id": unrelated_run_id, "raw_id": raw_ids[0]},
        ).scalar_one()

    transition_reject_status(
        reject_id,
        expected_status="NEW",
        target_status="INVESTIGATING",
    )
    correction_id = create_correction(
        reject_id,
        raw_ids[0],
        correction_notes="Synthetic validation correction",
        corrected_quantity_raw="2",
        corrected_price_raw="5.0",
        on_created=cleanup_owned_test_rows["register_correction_ids"],
    )

    load_dimensions_incremental(
        source_run_id,
        source_run_id=source_run_id,
    )
    approve_correction(correction_id)
    transition_reject_status(
        reject_id,
        expected_status="INVESTIGATING",
        target_status="READY_FOR_REPROCESS",
    )
    reprocessing_run_id = str(__import__("uuid").uuid4())
    try:
        reprocess_rejected_records(
            etl_run_id=reprocessing_run_id,
            reject_record_ids=[reject_id],
            on_run_created=cleanup_owned_test_rows["register_run"],
        )
    except Exception as error:
        raise RuntimeError(
            f"Reprocessing failed for owned RunID "
            f"{reprocessing_run_id}: {error}"
        ) from error

    with engine.connect() as connection:
        reject_row = connection.execute(
            text("""
                SELECT
                    RawRecordID,
                    RejectStatus,
                    ReprocessedETLRunID
                FROM etl_test.ETLRejectRecords
                WHERE RejectRecordID = :reject_id
            """),
            {"reject_id": reject_id},
        ).mappings().one()

        reprocessed_run_id = (
            str(reject_row["ReprocessedETLRunID"])
            if reject_row["ReprocessedETLRunID"] is not None
            else None
        )
        if reprocessed_run_id:
            cleanup_owned_test_rows["register_run"](reprocessed_run_id)

        fact_rows = connection.execute(
            text("""
                SELECT
                    RawRecordID,
                    Quantity,
                    UnitPrice,
                    LineAmount,
                    ProductKey
                FROM dw_test.FactRetailTransactions
                WHERE RawRecordID = :raw_id
            """),
            {"raw_id": raw_ids[0]},
        ).mappings().all()

        correction_status = connection.execute(
            text("""
                SELECT CorrectionStatus
                FROM etl_test.ETLRejectCorrections
                WHERE RawRecordID = :raw_id
            """),
            {"raw_id": raw_ids[0]},
        ).scalar_one()

        raw_row = connection.execute(
            text("""
                SELECT RawRecordID, QuantityRaw, StockCodeRaw
                FROM staging_test.RawRetailTransactions
                WHERE RawRecordID = :raw_id
            """),
            {"raw_id": raw_ids[0]},
        ).mappings().one()

    return {
        "raw_ids": raw_ids,
        "reject_id": reject_id,
        "unrelated_reject_id": unrelated_reject_id,
        "reject_row": reject_row,
        "fact_rows": fact_rows,
        "correction_status": correction_status,
        "raw_row": raw_row,
    }


def test_reprocessed_record_was_loaded(reprocessing_results):
    fact_rows = reprocessing_results["fact_rows"]

    assert len(fact_rows) == 1
    assert fact_rows[0]["Quantity"] == 2
    assert float(fact_rows[0]["LineAmount"]) == pytest.approx(10.00)


def test_reprocess_lifecycle_is_resolved(reprocessing_results):
    reject_row = reprocessing_results["reject_row"]
    assert reject_row["RejectStatus"] == "RESOLVED"
    assert reject_row["ReprocessedETLRunID"] is not None


def test_correction_was_applied(reprocessing_results):
    assert reprocessing_results["correction_status"] == "APPLIED"


def test_original_raw_data_remains_unchanged(reprocessing_results):
    raw_row = reprocessing_results["raw_row"]
    assert raw_row["QuantityRaw"] == "ABC"
    assert raw_row["StockCodeRaw"] == "VAL_STOCK_REPROCESS"


def test_unrequested_ready_reject_is_not_processed(reprocessing_results):
    with engine.connect() as connection:
        status = connection.execute(
            text("""
                SELECT RejectStatus
                FROM etl_test.ETLRejectRecords
                WHERE RejectRecordID = :reject_id
            """),
            {"reject_id": reprocessing_results["unrelated_reject_id"]},
        ).scalar_one()
    assert status == "READY_FOR_REPROCESS"


def test_repeated_invocation_does_not_duplicate_fact(
    reprocessing_results,
    cleanup_owned_test_rows,
):
    repeat_run_id = str(__import__("uuid").uuid4())
    with pytest.raises(ValueError, match="READY_FOR_REPROCESS"):
        reprocess_rejected_records(
            etl_run_id=repeat_run_id,
            reject_record_ids=[reprocessing_results["reject_id"]],
            on_run_created=cleanup_owned_test_rows["register_run"],
        )

    with engine.connect() as connection:
        fact_count = connection.execute(
            text("""
                SELECT COUNT_BIG(*)
                FROM dw_test.FactRetailTransactions
                WHERE RawRecordID = :raw_id
            """),
            {"raw_id": reprocessing_results["raw_ids"][0]},
        ).scalar_one()
    assert fact_count == 1

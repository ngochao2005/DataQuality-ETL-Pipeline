
import os

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Integration tests are disabled.",
)


def test_reprocessed_records_are_consistent():
    assert os.getenv("PIPELINE_ENV") == "TEST", (
        "Integration tests must run with PIPELINE_ENV=TEST"
    )

    from src.database import engine

    with engine.connect() as connection:
        # 1. Verify Fact records.
        fact_rows = connection.execute(
            text("""
                SELECT
                    RawRecordID,
                    Quantity,
                    UnitPrice,
                    LineAmount,
                    ProductKey
                FROM dw_test.FactRetailTransactions
                WHERE RawRecordID IN (4, 5)
                ORDER BY RawRecordID
            """)
        ).mappings().all()

        assert len(fact_rows) == 2

        fact_4 = next(
            row for row in fact_rows
            if row["RawRecordID"] == 4
        )
        fact_5 = next(
            row for row in fact_rows
            if row["RawRecordID"] == 5
        )

        assert fact_4["Quantity"] == 2
        assert float(fact_4["LineAmount"]) == pytest.approx(21.00)

        assert fact_5["Quantity"] == 1
        assert float(fact_5["LineAmount"]) == pytest.approx(5.00)

        # 2. Verify no duplicate RawRecordID in Fact.
        duplicate_count = connection.execute(
            text("""
                SELECT COUNT(*)
                FROM (
                    SELECT RawRecordID
                    FROM dw_test.FactRetailTransactions
                    WHERE RawRecordID IN (4, 5)
                    GROUP BY RawRecordID
                    HAVING COUNT(*) > 1
                ) AS D
            """)
        ).scalar_one()

        assert duplicate_count == 0

        # 3. Verify Reject lifecycle.
        reject_rows = connection.execute(
            text("""
                SELECT RawRecordID, RejectStatus
                FROM etl_test.ETLRejectRecords
                WHERE RawRecordID IN (4, 5)
            """)
        ).mappings().all()

        reject_status = {
            row["RawRecordID"]: row["RejectStatus"]
            for row in reject_rows
        }

        assert reject_status == {
            4: "RESOLVED",
            5: "RESOLVED",
        }

        # 4. Verify Correction lifecycle.
        correction_status = connection.execute(
            text("""
                SELECT CorrectionStatus
                FROM etl_test.ETLRejectCorrections
                WHERE RawRecordID = 4
            """)
        ).scalar_one()

        assert correction_status == "APPLIED"

        # 5. Verify original Raw data remains unchanged.
        raw_rows = connection.execute(
            text("""
                SELECT RawRecordID, QuantityRaw, StockCodeRaw
                FROM staging_test.RawRetailTransactions
                WHERE RawRecordID IN (4, 5)
            """)
        ).mappings().all()

        raw_data = {
            row["RawRecordID"]: row
            for row in raw_rows
        }

        assert len(raw_data) == 2
        assert raw_data[4]["QuantityRaw"] == "ABC"
        assert raw_data[5]["StockCodeRaw"] == "99999"

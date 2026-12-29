
import argparse
from uuid import UUID

from sqlalchemy import text

from src.database import engine
from src.config import (
    PIPELINE_ENV,
    STAGING_SCHEMA,
    ETL_SCHEMA,
)


# ============================================================
# ENVIRONMENT CONFIGURATION
# ============================================================

STAGING_TABLE = f"{STAGING_SCHEMA}.RawRetailTransactions"
ETL_LOG_TABLE = f"{ETL_SCHEMA}.ETLExecutionLog"
DQ_RESULTS_TABLE = f"{ETL_SCHEMA}.ETLDataQualityResults"
DUPLICATE_TABLE = f"{ETL_SCHEMA}.ETLDuplicateRecords"


# ============================================================
# DUPLICATE DETECTION SQL
# ============================================================

DETECT_DUPLICATES_SQL = text(f"""
    WITH RankedRecords AS (
        SELECT
            RawRecordID,

            MIN(RawRecordID) OVER (
                PARTITION BY
                    InvoiceRaw,
                    StockCodeRaw,
                    DescriptionRaw,
                    QuantityRaw,
                    InvoiceDateRaw,
                    PriceRaw,
                    CustomerIDRaw,
                    CountryRaw
            ) AS KeptRawRecordID,

            COUNT(*) OVER (
                PARTITION BY
                    InvoiceRaw,
                    StockCodeRaw,
                    DescriptionRaw,
                    QuantityRaw,
                    InvoiceDateRaw,
                    PriceRaw,
                    CustomerIDRaw,
                    CountryRaw
            ) AS GroupRecordCount,

            ROW_NUMBER() OVER (
                PARTITION BY
                    InvoiceRaw,
                    StockCodeRaw,
                    DescriptionRaw,
                    QuantityRaw,
                    InvoiceDateRaw,
                    PriceRaw,
                    CustomerIDRaw,
                    CountryRaw
                ORDER BY RawRecordID
            ) AS RowNumber

        FROM {STAGING_TABLE}
        WHERE ETLRunID = :etl_run_id
    )

    INSERT INTO {DUPLICATE_TABLE} (
        ETLRunID,
        RawRecordID,
        KeptRawRecordID,
        GroupRecordCount
    )
    SELECT
        :etl_run_id,
        RawRecordID,
        KeptRawRecordID,
        GroupRecordCount
    FROM RankedRecords
    WHERE RowNumber > 1;
""")


# ============================================================
# MAIN BUSINESS FUNCTION
# ============================================================

def run_duplicate_detection(etl_run_id: str) -> dict:
    """
    Detect exact duplicate records for one successful ETL run.

    Duplicate definition:
    All eight original source columns have identical values.

    The first record (lowest RawRecordID) is retained.
    Remaining records are stored in ETLDuplicateRecords.
    """

    try:
        etl_run_id = str(UUID(etl_run_id))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid ETL Run ID.")

    print("=" * 60)
    print("DUPLICATE DETECTION ENGINE")
    print(f"Environment: {PIPELINE_ENV}")
    print(f"ETL Run ID: {etl_run_id}")
    print("=" * 60)

    with engine.begin() as connection:

        # ----------------------------------------------------
        # 1. Validate ETL run
        # ----------------------------------------------------

        run_exists = connection.execute(
            text(f"""
                SELECT COUNT(*)
                FROM {ETL_LOG_TABLE} WITH (UPDLOCK, HOLDLOCK)
                WHERE ETLRunID = :etl_run_id
                  AND RunStatus = 'RUNNING'
            """),
            {"etl_run_id": etl_run_id},
        ).scalar_one()

        if run_exists == 0:
            raise ValueError(
                "Duplicate detection requires an ETL run in RUNNING status."
            )

        # ----------------------------------------------------
        # 2. Prevent duplicate execution
        # ----------------------------------------------------

        existing_result = connection.execute(
            text(f"""
                SELECT COUNT(*)
                FROM {DQ_RESULTS_TABLE}
                WHERE ETLRunID = :etl_run_id
                  AND RuleCode = 'DQ012'
            """),
            {"etl_run_id": etl_run_id},
        ).scalar_one()

        existing_duplicates = connection.execute(
            text(f"""
                SELECT COUNT(*)
                FROM {DUPLICATE_TABLE}
                WHERE ETLRunID = :etl_run_id
            """),
            {"etl_run_id": etl_run_id},
        ).scalar_one()

        if existing_result > 0 or existing_duplicates > 0:
            raise ValueError(
                "Duplicate detection has already been executed. "
                "Check previous results before retrying."
            )

        # ----------------------------------------------------
        # 3. Get total source records
        # ----------------------------------------------------

        total_records = connection.execute(
            text(f"""
                SELECT COUNT(*)
                FROM {STAGING_TABLE}
                WHERE ETLRunID = :etl_run_id
            """),
            {"etl_run_id": etl_run_id},
        ).scalar_one()

        if total_records == 0:
            raise ValueError(
                "No source records found for this ETL run."
            )

        # ----------------------------------------------------
        # 4. Detect and save duplicate records
        # ----------------------------------------------------

        connection.execute(
            DETECT_DUPLICATES_SQL,
            {"etl_run_id": etl_run_id},
        )

        # ----------------------------------------------------
        # 5. Calculate duplicate statistics
        # ----------------------------------------------------

        duplicate_records = connection.execute(
            text(f"""
                SELECT
                    COUNT(*) AS DuplicateExcessRecords,
                    COUNT(DISTINCT KeptRawRecordID)
                        AS DuplicateGroups
                FROM {DUPLICATE_TABLE}
                WHERE ETLRunID = :etl_run_id
            """),
            {"etl_run_id": etl_run_id},
        ).mappings().one()

        duplicate_excess = duplicate_records[
            "DuplicateExcessRecords"
        ]

        duplicate_groups = duplicate_records[
            "DuplicateGroups"
        ]

        representative_records = total_records - duplicate_excess

        pass_rate = (
            representative_records / total_records * 100
        )

        fail_rate = (
            duplicate_excess / total_records * 100
        )

        # ----------------------------------------------------
        # 6. Save aggregated DQ result
        # ----------------------------------------------------

        connection.execute(
            text(f"""
                INSERT INTO {DQ_RESULTS_TABLE} (
                    ETLRunID,
                    RuleCode,
                    RuleName,
                    RuleCategory,
                    Severity,
                    TotalRecords,
                    PassedRecords,
                    FailedRecords,
                    PassRate,
                    FailRate
                )
                VALUES (
                    :etl_run_id,
                    'DQ012',
                    'Duplicate records detection',
                    'UNIQUENESS',
                    'WARNING',
                    :total_records,
                    :passed_records,
                    :failed_records,
                    :pass_rate,
                    :fail_rate
                )
            """),
            {
                "etl_run_id": etl_run_id,
                "total_records": total_records,
                "passed_records": representative_records,
                "failed_records": duplicate_excess,
                "pass_rate": pass_rate,
                "fail_rate": fail_rate,
            },
        )

    # --------------------------------------------------------
    # 7. Display results
    # --------------------------------------------------------

    summary = {
        "etl_run_id": etl_run_id,
        "environment": PIPELINE_ENV,
        "total_records": total_records,
        "duplicate_groups": duplicate_groups,
        "duplicate_excess_records": duplicate_excess,
        "representative_records": representative_records,
        "pass_rate": round(pass_rate, 4),
        "fail_rate": round(fail_rate, 4),
        "status": "SUCCESS",
    }

    print(f"Total source records: {total_records:,}")
    print(f"Duplicate groups: {duplicate_groups:,}")
    print(f"Duplicate excess records: {duplicate_excess:,}")
    print(f"Unique/representative records: {representative_records:,}")
    print(f"Pass rate: {pass_rate:.4f}%")
    print(f"Fail rate: {fail_rate:.4f}%")
    print("-" * 60)
    print("Duplicate detection completed successfully.")

    return summary


# ============================================================
# COMMAND LINE INTERFACE
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="Detect exact duplicate source records."
    )

    parser.add_argument(
        "--etl-run-id",
        required=True,
        help="ETL Run ID to process.",
    )

    args = parser.parse_args()

    run_duplicate_detection(args.etl_run_id)


if __name__ == "__main__":
    main()

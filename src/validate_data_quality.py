
from uuid import UUID

from sqlalchemy import text

from src.database import engine
from src.config import (
    PIPELINE_ENV,
    STAGING_SCHEMA,
    ETL_SCHEMA,
)


STAGING_TABLE = f"{STAGING_SCHEMA}.RawRetailTransactions"
ETL_LOG_TABLE = f"{ETL_SCHEMA}.ETLExecutionLog"
DQ_RESULTS_TABLE = f"{ETL_SCHEMA}.ETLDataQualityResults"
REJECT_TABLE = f"{ETL_SCHEMA}.ETLRejectRecords"


# ============================================================
# DATA QUALITY RULES
# ============================================================

RULES = [
    {
        "code": "DQ001",
        "name": "Invoice must not be null or empty",
        "category": "COMPLETENESS",
        "severity": "ERROR",
        "priority": 1,
    },
    {
        "code": "DQ002",
        "name": "StockCode must not be null or empty",
        "category": "COMPLETENESS",
        "severity": "ERROR",
        "priority": 2,
    },
    {
        "code": "DQ003",
        "name": "InvoiceDate must be a valid datetime",
        "category": "VALIDITY",
        "severity": "ERROR",
        "priority": 3,
    },
    {
        "code": "DQ004",
        "name": "Quantity must be a valid integer",
        "category": "VALIDITY",
        "severity": "ERROR",
        "priority": 4,
    },
]


# ============================================================
# VALIDATION QUERY
# ============================================================

VALIDATION_SQL = text(f"""
    SELECT
        RawRecordID,
        RuleCode,
        RuleName,
        RuleCategory,
        Severity,
        Priority,
        ViolationMessage
    FROM {STAGING_TABLE} AS r
    CROSS APPLY (
        VALUES
        (
            'DQ001',
            'Invoice must not be null or empty',
            'COMPLETENESS',
            'ERROR',
            1,
            CASE
                WHEN InvoiceRaw IS NULL
                  OR LTRIM(RTRIM(InvoiceRaw)) = ''
                THEN 1 ELSE 0
            END,
            'Invoice is missing'
        ),
        (
            'DQ002',
            'StockCode must not be null or empty',
            'COMPLETENESS',
            'ERROR',
            2,
            CASE
                WHEN StockCodeRaw IS NULL
                  OR LTRIM(RTRIM(StockCodeRaw)) = ''
                THEN 1 ELSE 0
            END,
            'StockCode is missing'
        ),
        (
            'DQ003',
            'InvoiceDate must be a valid datetime',
            'VALIDITY',
            'ERROR',
            3,
            CASE
                WHEN InvoiceDateRaw IS NULL
                  OR LTRIM(RTRIM(InvoiceDateRaw)) = ''
                  OR TRY_CONVERT(
                      DATETIME2,
                      InvoiceDateRaw
                  ) IS NULL
                THEN 1 ELSE 0
            END,
            'InvoiceDate is invalid'
        ),
        (
            'DQ004',
            'Quantity must be a valid integer',
            'VALIDITY',
            'ERROR',
            4,
            CASE
                WHEN QuantityRaw IS NULL
                  OR TRY_CONVERT(INT, QuantityRaw) IS NULL
                THEN 1 ELSE 0
            END,
            'Quantity is not a valid integer'
        )
    ) AS v (
        RuleCode,
        RuleName,
        RuleCategory,
        Severity,
        Priority,
        IsViolation,
        ViolationMessage
    )
    WHERE r.ETLRunID = :etl_run_id
      AND v.IsViolation = 1
""")


# ============================================================
# VALIDATION PROCESS
# ============================================================

def run_validation(etl_run_id: str) -> dict:
    """
    Execute DQ001-DQ004 for one ETL run.

    This function is designed to be called by the ETL Orchestrator.
    All database writes are committed together or rolled back.
    """

    try:
        normalized_run_id = str(UUID(str(etl_run_id)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError(
            f"Invalid ETL Run ID: {etl_run_id}"
        ) from exc

    print("=" * 60)
    print("DATA QUALITY VALIDATION")
    print(f"Environment: {PIPELINE_ENV}")
    print(f"ETL Run ID: {normalized_run_id}")
    print(f"Staging table: {STAGING_TABLE}")
    print(f"ETL schema: {ETL_SCHEMA}")
    print("=" * 60)

    with engine.begin() as connection:

        # ----------------------------------------------------
        # 1. Verify ETL run
        # ----------------------------------------------------

        run_exists = connection.execute(
            text(f"""
                SELECT COUNT(*)
                FROM {ETL_LOG_TABLE} WITH (UPDLOCK, HOLDLOCK)
                WHERE ETLRunID = :etl_run_id
                  AND RunStatus = 'RUNNING'
            """),
            {"etl_run_id": normalized_run_id},
        ).scalar_one()

        if run_exists == 0:
            raise ValueError(
                "Data quality validation requires an ETL run in RUNNING status "
                f"in {ETL_LOG_TABLE}."
            )

        # ----------------------------------------------------
        # 2. Prevent duplicate execution
        # ----------------------------------------------------

        existing_results = connection.execute(
            text(f"""
                SELECT COUNT(*)
                FROM {DQ_RESULTS_TABLE}
                WHERE ETLRunID = :etl_run_id
            """),
            {"etl_run_id": normalized_run_id},
        ).scalar_one()

        if existing_results > 0:
            raise ValueError(
                "Validation results already exist for this ETL run. "
                "Do not run again without handling previous results."
            )

        # ----------------------------------------------------
        # 3. Count source records
        # ----------------------------------------------------

        total_records = connection.execute(
            text(f"""
                SELECT COUNT(*)
                FROM {STAGING_TABLE}
                WHERE ETLRunID = :etl_run_id
            """),
            {"etl_run_id": normalized_run_id},
        ).scalar_one()

        # ----------------------------------------------------
        # 4. Find violations
        # ----------------------------------------------------

        violations = connection.execute(
            VALIDATION_SQL,
            {"etl_run_id": normalized_run_id},
        ).mappings().all()

        print(f"Total source records: {total_records:,}")
        print(f"Total violations found: {len(violations):,}")

        # ----------------------------------------------------
        # 5. Save aggregated DQ results
        # ----------------------------------------------------

        for rule in RULES:

            failed_records = sum(
                1
                for violation in violations
                if violation["RuleCode"] == rule["code"]
            )

            passed_records = total_records - failed_records

            pass_rate = (
                passed_records / total_records * 100
                if total_records else 0
            )

            fail_rate = (
                failed_records / total_records * 100
                if total_records else 0
            )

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
                        :rule_code,
                        :rule_name,
                        :category,
                        :severity,
                        :total_records,
                        :passed_records,
                        :failed_records,
                        :pass_rate,
                        :fail_rate
                    )
                """),
                {
                    "etl_run_id": normalized_run_id,
                    "rule_code": rule["code"],
                    "rule_name": rule["name"],
                    "category": rule["category"],
                    "severity": rule["severity"],
                    "total_records": total_records,
                    "passed_records": passed_records,
                    "failed_records": failed_records,
                    "pass_rate": pass_rate,
                    "fail_rate": fail_rate,
                },
            )

            print(
                f"{rule['code']} | "
                f"Failed: {failed_records:,} | "
                f"Pass rate: {pass_rate:.4f}%"
            )

        # ----------------------------------------------------
        # 6. Group rejected records
        # ----------------------------------------------------

        rejected_records = {}

        for violation in violations:

            raw_record_id = violation["RawRecordID"]

            if raw_record_id not in rejected_records:
                rejected_records[raw_record_id] = []

            rejected_records[raw_record_id].append(violation)

        # ----------------------------------------------------
        # 7. Save reject records
        # ----------------------------------------------------

        reject_insert = text(f"""
            INSERT INTO {REJECT_TABLE} (
                ETLRunID,
                RawRecordID,
                PrimaryRuleCode,
                RejectionReason,
                ViolationDetails
            )
            VALUES (
                :etl_run_id,
                :raw_record_id,
                :primary_rule_code,
                :rejection_reason,
                :violation_details
            )
        """)

        reject_data = []

        for raw_record_id, record_violations in rejected_records.items():

            primary_violation = min(
                record_violations,
                key=lambda item: item["Priority"],
            )

            details = "; ".join(
                f"{item['RuleCode']}: {item['ViolationMessage']}"
                for item in record_violations
            )

            reject_data.append({
                "etl_run_id": normalized_run_id,
                "raw_record_id": raw_record_id,
                "primary_rule_code": primary_violation["RuleCode"],
                "rejection_reason": primary_violation["ViolationMessage"],
                "violation_details": details,
            })

        if reject_data:
            connection.execute(reject_insert, reject_data)

        # ----------------------------------------------------
        # 8. Return execution summary
        # ----------------------------------------------------

        summary = {
            "etl_run_id": normalized_run_id,
            "environment": PIPELINE_ENV,
            "total_records": total_records,
            "total_violations": len(violations),
            "rejected_records": len(reject_data),
            "validation_rules": len(RULES),
            "status": "SUCCESS",
        }

    print("-" * 60)
    print(f"Total source records: {summary['total_records']:,}")
    print(f"Rejected records: {summary['rejected_records']:,}")
    print("Validation results saved successfully.")
    print("=" * 60)

    return summary


# ============================================================
# CLI ENTRY POINT
# ============================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Run DQ001-DQ004 validation for an ETL run."
    )

    parser.add_argument(
        "--etl-run-id",
        required=True,
        help="ETL Run ID to validate.",
    )

    args = parser.parse_args()

    run_validation(args.etl_run_id)


if __name__ == "__main__":
    main()

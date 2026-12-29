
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
BUSINESS_EXCEPTIONS_TABLE = f"{ETL_SCHEMA}.ETLBusinessExceptions"


# ============================================================
# BUSINESS EXCEPTION RULES
# ============================================================

RULES = [
    {
        "code": "DQ008",
        "name": "Cancellation transactions",
        "category": "BUSINESS_EXCEPTION",
        "description": "Invoice starts with C",
        "condition": """
            UPPER(LTRIM(RTRIM(InvoiceRaw))) LIKE 'C%'
        """,
    },
    {
        "code": "DQ009",
        "name": "Negative quantity outside cancellation",
        "category": "BUSINESS_EXCEPTION",
        "description": "Negative quantity without cancellation invoice",
        "condition": """
            TRY_CONVERT(INT, QuantityRaw) < 0
            AND UPPER(LTRIM(RTRIM(InvoiceRaw))) NOT LIKE 'C%'
        """,
    },
    {
        "code": "DQ010",
        "name": "Zero price transactions",
        "category": "BUSINESS_EXCEPTION",
        "description": "Price equals zero",
        "condition": """
            TRY_CONVERT(DECIMAL(18,4), PriceRaw) = 0
        """,
    },
    {
        "code": "DQ011",
        "name": "Negative price transactions",
        "category": "BUSINESS_EXCEPTION",
        "description": "Price is negative",
        "condition": """
            TRY_CONVERT(DECIMAL(18,4), PriceRaw) < 0
        """,
    },
]


# ============================================================
# MAIN BUSINESS FUNCTION
# ============================================================

def run_business_exception_detection(etl_run_id: str) -> dict:
    """
    Detect business exceptions for one successful ETL run.

    Saves:
    - Detailed exceptions in ETLBusinessExceptions.
    - Aggregated results in ETLDataQualityResults.
    """

    try:
        etl_run_id = str(UUID(etl_run_id))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid ETL Run ID.")

    print("=" * 60)
    print("BUSINESS EXCEPTION DETECTION ENGINE")
    print(f"Environment: {PIPELINE_ENV}")
    print(f"ETL Run ID: {etl_run_id}")
    print("=" * 60)

    results = []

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
                "Business exception detection requires an ETL run in RUNNING status."
            )

        # ----------------------------------------------------
        # 2. Get total source records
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
            raise ValueError("No source records found.")

        # ----------------------------------------------------
        # 3. Prevent duplicate execution
        # ----------------------------------------------------

        rule_codes = [rule["code"] for rule in RULES]
        rule_params = {
            f"rule_{index}": code
            for index, code in enumerate(rule_codes)
        }

        rule_placeholders = ", ".join(
            f":rule_{index}" for index in range(len(rule_codes))
        )

        existing_rules = connection.execute(
            text(f"""
                SELECT RuleCode
                FROM {DQ_RESULTS_TABLE}
                WHERE ETLRunID = :etl_run_id
                  AND RuleCode IN ({rule_placeholders})
            """),
            {
                "etl_run_id": etl_run_id,
                **rule_params,
            },
        ).scalars().all()

        existing_exceptions = connection.execute(
            text(f"""
                SELECT COUNT(*)
                FROM {BUSINESS_EXCEPTIONS_TABLE}
                WHERE ETLRunID = :etl_run_id
            """),
            {"etl_run_id": etl_run_id},
        ).scalar_one()

        if existing_rules or existing_exceptions > 0:
            raise ValueError(
                "Business exception detection has already been "
                f"executed or partially recorded. Existing rules: "
                f"{existing_rules}. Check previous results before retrying."
            )

        # ----------------------------------------------------
        # 4. Process each business rule
        # ----------------------------------------------------

        for rule in RULES:

            condition = rule["condition"]

            # Count violations
            count_sql = text(f"""
                SELECT COUNT(*)
                FROM {STAGING_TABLE}
                WHERE ETLRunID = :etl_run_id
                  AND ({condition})
            """)

            failed_records = connection.execute(
                count_sql,
                {"etl_run_id": etl_run_id},
            ).scalar_one()

            passed_records = total_records - failed_records

            pass_rate = passed_records / total_records * 100
            fail_rate = failed_records / total_records * 100

            # Save detailed exception records
            insert_exception_sql = text(f"""
                INSERT INTO {BUSINESS_EXCEPTIONS_TABLE} (
                    ETLRunID,
                    RawRecordID,
                    RuleCode,
                    ExceptionType,
                    ExceptionDescription
                )
                SELECT
                    :etl_run_id,
                    RawRecordID,
                    :rule_code,
                    :exception_type,
                    :description
                FROM {STAGING_TABLE}
                WHERE ETLRunID = :etl_run_id
                  AND ({condition})
            """)

            connection.execute(
                insert_exception_sql,
                {
                    "etl_run_id": etl_run_id,
                    "rule_code": rule["code"],
                    "exception_type": rule["name"],
                    "description": rule["description"],
                },
            )

            # Save aggregated DQ result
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
                    "rule_code": rule["code"],
                    "rule_name": rule["name"],
                    "category": rule["category"],
                    "total_records": total_records,
                    "passed_records": passed_records,
                    "failed_records": failed_records,
                    "pass_rate": pass_rate,
                    "fail_rate": fail_rate,
                },
            )

            result = {
                "rule_code": rule["code"],
                "rule_name": rule["name"],
                "total_records": total_records,
                "failed_records": failed_records,
                "passed_records": passed_records,
                "pass_rate": round(pass_rate, 4),
                "fail_rate": round(fail_rate, 4),
            }

            results.append(result)

            print(
                f"{rule['code']} | "
                f"Exceptions: {failed_records:,} | "
                f"Pass rate: {pass_rate:.4f}%"
            )

    # --------------------------------------------------------
    # 5. Build summary
    # --------------------------------------------------------

    total_exception_records = sum(
        result["failed_records"] for result in results
    )

    summary = {
        "etl_run_id": etl_run_id,
        "environment": PIPELINE_ENV,
        "total_records": total_records,
        "rules_executed": len(results),
        "total_exception_records_across_rules": (
            total_exception_records
        ),
        "results": results,
        "status": "SUCCESS",
    }

    print("-" * 60)
    print(f"Total source records: {total_records:,}")
    print(f"Business rules executed: {len(results)}")
    print(
        "Total exception records across rules: "
        f"{total_exception_records:,}"
    )
    print("Business exception detection completed successfully.")

    return summary


# ============================================================
# COMMAND LINE INTERFACE
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="Detect business exceptions."
    )

    parser.add_argument(
        "--etl-run-id",
        required=True,
        help="ETL Run ID to process.",
    )

    args = parser.parse_args()

    run_business_exception_detection(args.etl_run_id)


if __name__ == "__main__":
    main()

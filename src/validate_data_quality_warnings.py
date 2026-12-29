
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


# ============================================================
# DATA QUALITY WARNING RULES
# ============================================================

RULES = [
    {
        "code": "DQ005",
        "name": "Country must not be missing",
        "category": "COMPLETENESS",
        "severity": "WARNING",
        "column": "CountryRaw",
    },
    {
        "code": "DQ006",
        "name": "Customer ID must not be missing",
        "category": "COMPLETENESS",
        "severity": "WARNING",
        "column": "CustomerIDRaw",
    },
    {
        "code": "DQ007",
        "name": "Description must not be missing",
        "category": "COMPLETENESS",
        "severity": "WARNING",
        "column": "DescriptionRaw",
    },
]


# ============================================================
# VALIDATION PROCESS
# ============================================================

def run_warning_validation(etl_run_id: str) -> dict:
    """
    Execute DQ005-DQ007 warning checks for one ETL run.

    Missing values are recorded as warnings.
    They are not inserted into ETLRejectRecords.
    """

    try:
        normalized_run_id = str(UUID(str(etl_run_id)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError(
            f"Invalid ETL Run ID: {etl_run_id}"
        ) from exc

    print("=" * 60)
    print("DATA QUALITY WARNING VALIDATION")
    print(f"Environment: {PIPELINE_ENV}")
    print(f"ETL Run ID: {normalized_run_id}")
    print("=" * 60)

    results = []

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
                "Warning validation requires an ETL run in RUNNING status."
            )

        # ----------------------------------------------------
        # 2. Count source records
        # ----------------------------------------------------

        total_records = connection.execute(
            text(f"""
                SELECT COUNT(*)
                FROM {STAGING_TABLE}
                WHERE ETLRunID = :etl_run_id
            """),
            {"etl_run_id": normalized_run_id},
        ).scalar_one()

        if total_records == 0:
            raise ValueError("No source records found.")

        # ----------------------------------------------------
        # 3. Check and execute warning rules
        # ----------------------------------------------------

        for rule in RULES:

            existing = connection.execute(
                text(f"""
                    SELECT COUNT(*)
                    FROM {DQ_RESULTS_TABLE}
                    WHERE ETLRunID = :etl_run_id
                      AND RuleCode = :rule_code
                """),
                {
                    "etl_run_id": normalized_run_id,
                    "rule_code": rule["code"],
                },
            ).scalar_one()

            if existing > 0:
                raise ValueError(
                    f"{rule['code']} already exists. "
                    "No duplicate result will be inserted."
                )

            # Column names come only from the fixed RULES list.
            count_sql = text(f"""
                SELECT COUNT(*)
                FROM {STAGING_TABLE}
                WHERE ETLRunID = :etl_run_id
                  AND (
                      {rule['column']} IS NULL
                      OR LTRIM(RTRIM({rule['column']})) = ''
                  )
            """)

            failed_records = connection.execute(
                count_sql,
                {"etl_run_id": normalized_run_id},
            ).scalar_one()

            passed_records = total_records - failed_records

            pass_rate = passed_records / total_records * 100
            fail_rate = failed_records / total_records * 100

            # ------------------------------------------------
            # 4. Save aggregated warning result
            # ------------------------------------------------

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

            result = {
                "rule_code": rule["code"],
                "total_records": total_records,
                "failed_records": failed_records,
                "passed_records": passed_records,
                "pass_rate": round(pass_rate, 4),
                "fail_rate": round(fail_rate, 4),
            }

            results.append(result)

            print(
                f"{rule['code']} | "
                f"Missing: {failed_records:,} | "
                f"Pass rate: {pass_rate:.4f}%"
            )

    summary = {
        "etl_run_id": normalized_run_id,
        "environment": PIPELINE_ENV,
        "total_records": total_records,
        "warning_rules": len(RULES),
        "total_missing_values": sum(
            result["failed_records"] for result in results
        ),
        "results": results,
        "status": "SUCCESS",
    }

    print("-" * 60)
    print("Warning validation completed successfully.")
    print(f"Total source records: {total_records:,}")
    print(f"Warning rules executed: {len(RULES)}")
    print(
        f"Total missing values across rules: "
        f"{summary['total_missing_values']:,}"
    )
    print("=" * 60)

    return summary


# ============================================================
# CLI ENTRY POINT
# ============================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Run DQ005-DQ007 warning validation."
    )

    parser.add_argument(
        "--etl-run-id",
        required=True,
        help="ETL Run ID to validate.",
    )

    args = parser.parse_args()

    run_warning_validation(args.etl_run_id)


if __name__ == "__main__":
    main()

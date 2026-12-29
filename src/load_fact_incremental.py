
from __future__ import annotations

import argparse
import json
from uuid import UUID

from sqlalchemy import text

from src.config import (
    PIPELINE_ENV,
    STAGING_VIEW,
    DW_SCHEMA,
    ETL_SCHEMA,
)
from src.database import engine
from src.fact_candidate_validation import candidate_classification_select


PIPELINE_NAME = "OnlineRetail_Incremental_Fact_Load"

REJECT_TABLE = f"{ETL_SCHEMA}.ETLRejectRecords"
LOG_TABLE = f"{ETL_SCHEMA}.ETLExecutionLog"
FACT_TABLE = f"{DW_SCHEMA}.FactRetailTransactions"
DQ_RESULTS_TABLE = f"{ETL_SCHEMA}.ETLDataQualityResults"
DUPLICATE_TABLE = f"{ETL_SCHEMA}.ETLDuplicateRecords"



CREATE_CANDIDATE_TABLE_SQL = f"""
DROP TABLE IF EXISTS #IncrementalCandidates;

CREATE TABLE #IncrementalCandidates
(
    RawRecordID bigint NOT NULL,
    SourceETLRunID uniqueidentifier NOT NULL,
    InvoiceRaw nvarchar(100) COLLATE DATABASE_DEFAULT NULL,
    StockCodeRaw nvarchar(100) COLLATE DATABASE_DEFAULT NULL,
    DescriptionRaw nvarchar(500) COLLATE DATABASE_DEFAULT NULL,
    QuantityRaw nvarchar(100) COLLATE DATABASE_DEFAULT NULL,
    InvoiceDateRaw nvarchar(100) COLLATE DATABASE_DEFAULT NULL,
    PriceRaw nvarchar(100) COLLATE DATABASE_DEFAULT NULL,
    CustomerIDRaw nvarchar(100) COLLATE DATABASE_DEFAULT NULL,
    CountryRaw nvarchar(200) COLLATE DATABASE_DEFAULT NULL
);
"""


CREATE_CANDIDATES_SQL = f"""
INSERT INTO #IncrementalCandidates
(
    RawRecordID,
    SourceETLRunID,
    InvoiceRaw,
    StockCodeRaw,
    DescriptionRaw,
    QuantityRaw,
    InvoiceDateRaw,
    PriceRaw,
    CustomerIDRaw,
    CountryRaw
)
SELECT
    R.RawRecordID,
    R.ETLRunID,
    R.InvoiceRaw,
    R.StockCodeRaw,
    R.DescriptionRaw,
    R.QuantityRaw,
    R.InvoiceDateRaw,
    R.PriceRaw,
    R.CustomerIDRaw,
    R.CountryRaw
FROM {STAGING_VIEW} AS R
WHERE R.ETLRunID = :etl_run_id

  -- Prevent loading the same source record more than once.
  AND NOT EXISTS
  (
      SELECT 1
      FROM {FACT_TABLE} AS F
      WHERE F.RawRecordID = R.RawRecordID
  )

  -- Exclude records already handled by the Reject/Quarantine workflow.
  AND NOT EXISTS
  (
      SELECT 1
      FROM {REJECT_TABLE} AS RJ
      WHERE RJ.RawRecordID = R.RawRecordID
  )

  -- ETLDuplicateRecords stores excess rows only. Scope the exclusion to the
  -- duplicate detection result for this source run; the kept row is untouched.
  AND NOT EXISTS
  (
      SELECT 1
      FROM {DUPLICATE_TABLE} AS D
      WHERE D.ETLRunID = R.ETLRunID
        AND D.RawRecordID = R.RawRecordID
  );
"""


CREATE_CANDIDATE_INDEX_SQL = """
CREATE UNIQUE CLUSTERED INDEX IX_IncrementalCandidates_RawRecordID
    ON #IncrementalCandidates(RawRecordID);
"""


DUPLICATE_DETECTION_STATUS_SQL = f"""
SELECT
    (SELECT COUNT_BIG(*)
     FROM {STAGING_VIEW} AS R
     WHERE R.ETLRunID = :etl_run_id) AS SourceRecordCount,
    (SELECT COUNT_BIG(*)
     FROM {DQ_RESULTS_TABLE} AS DQ
     WHERE DQ.ETLRunID = :etl_run_id
       AND DQ.RuleCode = 'DQ012') AS DuplicateDetectionResultCount,
    (SELECT MAX(DQ.FailedRecords)
     FROM {DQ_RESULTS_TABLE} AS DQ
     WHERE DQ.ETLRunID = :etl_run_id
       AND DQ.RuleCode = 'DQ012') AS DuplicateExcessCount,
    (SELECT COUNT_BIG(*)
     FROM {DUPLICATE_TABLE} AS D
     WHERE D.ETLRunID = :etl_run_id) AS DuplicateInventoryCount,
    (SELECT COUNT_BIG(*)
     FROM {DUPLICATE_TABLE} AS D
     WHERE D.ETLRunID = :etl_run_id
       AND (
           D.GroupRecordCount <= 1
           OR D.RawRecordID = D.KeptRawRecordID
           OR NOT EXISTS (
               SELECT 1 FROM {STAGING_VIEW} AS R
               WHERE R.ETLRunID = D.ETLRunID
                 AND R.RawRecordID = D.RawRecordID
           )
           OR NOT EXISTS (
               SELECT 1 FROM {STAGING_VIEW} AS K
               WHERE K.ETLRunID = D.ETLRunID
                 AND K.RawRecordID = D.KeptRawRecordID
           )
       )) AS InvalidDuplicateInventoryCount;
"""


def _require_duplicate_detection(
    source_record_count: int,
    result_count: int,
    duplicate_excess_count: int = 0,
    duplicate_inventory_count: int = 0,
    invalid_duplicate_inventory_count: int = 0,
) -> None:
    """Require a completed DQ012 result before loading a non-empty source run."""

    counts = (
        source_record_count,
        result_count,
        duplicate_excess_count,
        duplicate_inventory_count,
        invalid_duplicate_inventory_count,
    )
    if any(value is None or value < 0 for value in counts):
        raise ValueError("Duplicate detection counts cannot be negative.")
    if source_record_count and result_count != 1:
        raise RuntimeError(
            "Fact loading requires exactly one completed DQ012 duplicate-detection "
            "result for a non-empty source run."
        )
    if source_record_count and (
        duplicate_excess_count != duplicate_inventory_count
        or invalid_duplicate_inventory_count != 0
    ):
        raise RuntimeError(
            "DQ012 duplicate counts do not match a valid, run-scoped "
            "ETLDuplicateRecords inventory."
        )
    if not source_record_count and duplicate_inventory_count:
        raise RuntimeError(
            "Duplicate inventory exists for a source run with no staging rows."
        )
    if not source_record_count and result_count:
        raise RuntimeError(
            "DQ012 duplicate-detection result exists for a source run with no staging rows."
        )


CLASSIFY_CANDIDATES_SQL = f"""
DROP TABLE IF EXISTS #ClassifiedCandidates;
SELECT CandidateClassification.*
INTO #ClassifiedCandidates
FROM (
{candidate_classification_select("#IncrementalCandidates", DW_SCHEMA)}
) AS CandidateClassification;

CREATE UNIQUE CLUSTERED INDEX IX_ClassifiedCandidates_RawRecordID
    ON #ClassifiedCandidates(RawRecordID);
"""


INSERT_REJECTS_SQL = f"""
INSERT INTO {REJECT_TABLE}
(
    ETLRunID,
    RawRecordID,
    PrimaryRuleCode,
    RejectionReason,
    ViolationDetails
)
SELECT
    :etl_run_id,
    C.RawRecordID,
    CASE
        WHEN C.InvalidInvoice = 1 THEN 'DQ001'
        WHEN C.InvalidStockCode = 1 THEN 'DQ002'
        WHEN C.InvalidDate = 1 THEN 'DQ003'
        WHEN C.InvalidQuantity = 1 THEN 'DQ004'
        WHEN C.InvalidPrice = 1 THEN 'DQ_PRICE_INVALID'
        WHEN C.InvalidNegativePrice = 1 THEN 'DQ011'
        WHEN C.MissingDate = 1 THEN 'DQ_DATE_MAPPING'
        WHEN C.MissingProduct = 1 THEN 'DQ_PRODUCT_MAP'
        WHEN C.MissingCountry = 1 THEN 'DQ_COUNTRY_MAP'
        ELSE 'DQ_VALIDATION'
    END,
    CASE WHEN C.InvalidNegativePrice = 1
         THEN N'DQ011: Negative PriceRaw is invalid for Fact Retail Transactions.'
         ELSE N'Candidate failed one or more pre-load validation rules.' END,
    (
        SELECT
            C.InvalidInvoice AS invalid_invoice,
            C.InvalidStockCode AS invalid_stock_code,
            C.InvalidDate AS invalid_date,
            C.InvalidQuantity AS invalid_quantity,
            C.InvalidPrice AS invalid_price,
            C.InvalidNegativePrice AS invalid_negative_price,
            C.MissingDate AS missing_date_mapping,
            C.MissingProduct AS missing_product_mapping,
            C.MissingCountry AS missing_country_mapping,
            C.InvoiceRaw AS invoice,
            C.StockCodeRaw AS stock_code,
            C.QuantityRaw AS quantity,
            C.InvoiceDateRaw AS invoice_date,
            C.PriceRaw AS price,
            C.CountryRaw AS country
        FOR JSON PATH, WITHOUT_ARRAY_WRAPPER
    )
FROM #ClassifiedCandidates AS C
WHERE C.IsValid = 0;
"""


INSERT_FACT_SQL = f"""
INSERT INTO {FACT_TABLE}
(
    DateKey, ProductKey, CustomerKey, CountryKey,
    RawRecordID, ETLRunID, InvoiceNumber, InvoiceDate,
    Quantity, UnitPrice, TransactionType
)
OUTPUT INSERTED.RawRecordID INTO #InsertedFactRecords (RawRecordID)
SELECT
    C.DateKey,
    C.ProductKey,
    C.CustomerKey,
    C.CountryKey,
    C.RawRecordID,
    :etl_run_id,
    C.InvoiceRaw,
    C.ParsedInvoiceDate,
    C.ParsedQuantity,
    C.ParsedPrice,
    CASE
        WHEN UPPER(LTRIM(RTRIM(C.InvoiceRaw))) LIKE 'C%'
            THEN 'CANCELLATION'
        WHEN LTRIM(RTRIM(C.DescriptionRaw)) = 'Adjust bad debt'
            THEN 'BAD_DEBT_ADJUSTMENT'
        WHEN C.ParsedQuantity < 0
            THEN 'NEGATIVE_QUANTITY_EXCEPTION'
        WHEN C.ParsedPrice = 0
            THEN 'ZERO_PRICE'
        ELSE 'NORMAL_TRANSACTION'
    END
FROM #ClassifiedCandidates AS C
WHERE C.IsValid = 1
  AND NOT EXISTS
  (
      SELECT 1
      FROM {FACT_TABLE} AS F
      WHERE F.RawRecordID = C.RawRecordID
  );
"""


def _scalar(connection, sql: str, params: dict | None = None) -> int:
    return int(connection.execute(text(sql), params or {}).scalar_one())


def _prepare_incremental_candidates(connection, etl_run_id: str) -> int:
    """Build and classify candidates while the temp table is in session scope.

    SQL Server drops a local temp table when it was created inside a nested
    parameterized batch. Create the empty table in an unparameterized outer
    batch, then populate it with the run ID as a bound parameter on this same
    connection. Classification is materialized before the candidate table is
    dropped, so the remaining Fact workflow reads only #ClassifiedCandidates.
    """

    try:
        connection.execute(text(CREATE_CANDIDATE_TABLE_SQL))
        connection.execute(
            text(CREATE_CANDIDATES_SQL),
            {"etl_run_id": etl_run_id},
        )
        connection.execute(text(CREATE_CANDIDATE_INDEX_SQL))

        candidate_count = _scalar(
            connection,
            "SELECT COUNT_BIG(*) FROM #IncrementalCandidates",
        )
        if candidate_count:
            connection.execute(text(CLASSIFY_CANDIDATES_SQL))
        return candidate_count
    finally:
        connection.execute(
            text("DROP TABLE IF EXISTS #IncrementalCandidates")
        )


def _classify_fact_outcome(
    candidate_count: int,
    loaded_count: int,
    rejected_count: int,
) -> tuple[str, str]:
    """Return the Fact status and a specific operational outcome."""

    if min(candidate_count, loaded_count, rejected_count) < 0:
        raise ValueError("Fact outcome counts cannot be negative.")

    if candidate_count == 0:
        if loaded_count or rejected_count:
            raise RuntimeError(
                "Fact outcome counts do not match the candidate count."
            )
        return "NO_NEW_DATA", "NO_CANDIDATES"

    if loaded_count + rejected_count != candidate_count:
        raise RuntimeError(
            "Fact outcome counts do not account for every candidate."
        )

    if rejected_count == candidate_count:
        return "PARTIAL_SUCCESS", "ALL_CANDIDATES_QUARANTINED"

    if rejected_count:
        return "PARTIAL_SUCCESS", "LOADED_WITH_REJECTS"

    return "SUCCESS", "FACTS_LOADED"




def load_incremental_fact(etl_run_id: str) -> dict:
    try:
        etl_run_id = str(UUID(etl_run_id))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid ETL Run ID.")

    candidate_count = 0
    loaded_count = 0
    rejected_count = 0

    print("=" * 68)
    print("INCREMENTAL FACT LOAD - REJECT / QUARANTINE")
    print(f"Environment: {PIPELINE_ENV}")
    print(f"Staging source: {STAGING_VIEW}")
    print(f"Data Warehouse schema: {DW_SCHEMA}")
    print(f"ETL Run ID: {etl_run_id}")
    print("=" * 68)

    try:
        with engine.begin() as connection:

            # 1. Validate the existing ETL Run.
            run_status = connection.execute(
                text(f"""
                    SELECT RunStatus
                    FROM {LOG_TABLE}
                    WITH (UPDLOCK, HOLDLOCK)
                    WHERE ETLRunID = :etl_run_id
                """),
                {"etl_run_id": etl_run_id},
            ).scalar_one_or_none()

            if run_status != "RUNNING":
                raise ValueError(
                    "Fact loading requires an existing ETL Run in RUNNING status. "
                    f"Current status: {run_status}"
                )

            duplicate_status = connection.execute(
                text(DUPLICATE_DETECTION_STATUS_SQL),
                {"etl_run_id": etl_run_id},
            ).mappings().one()
            _require_duplicate_detection(
                int(duplicate_status["SourceRecordCount"]),
                int(duplicate_status["DuplicateDetectionResultCount"]),
                int(duplicate_status["DuplicateExcessCount"] or 0),
                int(duplicate_status["DuplicateInventoryCount"]),
                int(duplicate_status["InvalidDuplicateInventoryCount"]),
            )

            # 2. Find candidates belonging only to this ETL Run.
            print("\n[1/5] Finding incremental candidates...")

            candidate_count = _prepare_incremental_candidates(
                connection,
                etl_run_id,
            )

            print(f"Candidate records: {candidate_count:,}")

            if candidate_count == 0:
                run_status, run_outcome = _classify_fact_outcome(0, 0, 0)
                print("No new records to process.")

            else:
                # 4. Classify candidates.
                print("\n[2/5] Classifying candidates...")

                summary = connection.execute(
                    text("""
                        SELECT
                            COUNT_BIG(*) AS TotalCandidates,
                            SUM(CASE WHEN IsValid = 1 THEN 1 ELSE 0 END)
                                AS ValidRecords,
                            SUM(CASE WHEN IsValid = 0 THEN 1 ELSE 0 END)
                                AS RejectedRecords,
                            SUM(CASE WHEN InvalidDate = 1 THEN 1 ELSE 0 END)
                                AS InvalidDates,
                            SUM(CASE WHEN InvalidQuantity = 1 THEN 1 ELSE 0 END)
                                AS InvalidQuantities,
                            SUM(CASE WHEN InvalidPrice = 1 THEN 1 ELSE 0 END)
                                AS InvalidPrices,
                            SUM(CASE WHEN InvalidNegativePrice = 1 THEN 1 ELSE 0 END)
                                AS InvalidNegativePrices,
                            SUM(CASE WHEN MissingDate = 1 THEN 1 ELSE 0 END)
                                AS MissingDateMappings,
                            SUM(CASE WHEN MissingProduct = 1 THEN 1 ELSE 0 END)
                                AS MissingProductMappings,
                            SUM(CASE WHEN MissingCountry = 1 THEN 1 ELSE 0 END)
                                AS MissingCountryMappings
                        FROM #ClassifiedCandidates
                    """)
                ).mappings().one()

                classified_candidate_count = int(
                    summary["TotalCandidates"] or 0
                )
                valid_candidate_count = int(summary["ValidRecords"] or 0)
                rejected_count = int(summary["RejectedRecords"] or 0)
                if (
                    classified_candidate_count != candidate_count
                    or valid_candidate_count + rejected_count
                    != classified_candidate_count
                ):
                    raise RuntimeError(
                        "Candidate classification counts do not match "
                        "the selected candidate set."
                    )

                # Quarantine-only batches and no-op runs do not need the
                # UNKNOWN customer dimension. Valid Fact inserts do.
                if valid_candidate_count:
                    unknown_count = _scalar(
                        connection,
                        f"""
                            SELECT COUNT_BIG(*)
                            FROM {DW_SCHEMA}.DimCustomer
                            WHERE CustomerKey = 0
                              AND IsUnknown = 1
                        """,
                    )

                    if unknown_count != 1:
                        raise RuntimeError(
                            "DimCustomer must contain exactly one UNKNOWN "
                            "customer with CustomerKey = 0."
                        )

                    print("UNKNOWN customer validation: PASS")

                print(f"Valid records: {summary['ValidRecords'] or 0:,}")
                print(f"Rejected records: {rejected_count:,}")
                print(f"Invalid dates: {summary['InvalidDates'] or 0:,}")
                print(
                    f"Invalid quantities: "
                    f"{summary['InvalidQuantities'] or 0:,}"
                )
                print(f"Invalid prices: {summary['InvalidPrices'] or 0:,}")
                print(
                    f"Negative prices rejected by DQ011: "
                    f"{summary['InvalidNegativePrices'] or 0:,}"
                )
                print(
                    f"Missing date mappings: "
                    f"{summary['MissingDateMappings'] or 0:,}"
                )
                print(
                    f"Missing product mappings: "
                    f"{summary['MissingProductMappings'] or 0:,}"
                )
                print(
                    f"Missing country mappings: "
                    f"{summary['MissingCountryMappings'] or 0:,}"
                )

                # 5. Write invalid records to Reject/Quarantine.
                print("\n[3/5] Writing rejected records to quarantine...")

                if rejected_count:
                    connection.execute(
                        text(INSERT_REJECTS_SQL),
                        {"etl_run_id": etl_run_id},
                    )

                print(f"Rejected records written: {rejected_count:,}")

                # 6. Insert valid records into Fact.
                print("\n[4/5] Loading valid records into Fact...")

                expected_valid_ids = {
                    int(raw_record_id)
                    for raw_record_id in connection.execute(
                        text("""
                            SELECT RawRecordID
                            FROM #ClassifiedCandidates
                            WHERE IsValid = 1
                        """)
                    ).scalars().all()
                }
                if len(expected_valid_ids) != valid_candidate_count:
                    raise RuntimeError(
                        "Valid candidate IDs do not match the classified count."
                    )

                connection.execute(text("""
                    DROP TABLE IF EXISTS #InsertedFactRecords;
                    CREATE TABLE #InsertedFactRecords
                    (
                        RawRecordID bigint NOT NULL
                    );
                """))
                connection.execute(
                    text(INSERT_FACT_SQL),
                    {"etl_run_id": etl_run_id},
                )
                inserted_raw_id_rows = [
                    int(raw_record_id)
                    for raw_record_id in connection.execute(
                        text("""
                            SELECT RawRecordID
                            FROM #InsertedFactRecords
                        """)
                    ).scalars().all()
                ]
                inserted_raw_ids = set(inserted_raw_id_rows)
                if (
                    len(inserted_raw_id_rows) != len(inserted_raw_ids)
                    or inserted_raw_ids != expected_valid_ids
                ):
                    raise RuntimeError(
                        "Fact insert output did not match the valid candidate IDs."
                    )

                # 7. Verify valid records were inserted.
                invalid_fact_rows = _scalar(
                    connection,
                    f"""
                        SELECT COUNT_BIG(*)
                        FROM #ClassifiedCandidates AS C
                        LEFT JOIN {FACT_TABLE} AS F
                          ON F.RawRecordID = C.RawRecordID
                        WHERE C.IsValid = 1
                          AND
                          (
                              F.RawRecordID IS NULL
                              OR F.ETLRunID <> :etl_run_id
                              OR F.DateKey <> C.DateKey
                              OR F.ProductKey <> C.ProductKey
                              OR F.CustomerKey <> C.CustomerKey
                              OR F.CountryKey <> C.CountryKey
                              OR F.InvoiceNumber <> C.InvoiceRaw
                              OR F.InvoiceDate <> C.ParsedInvoiceDate
                              OR F.Quantity <> C.ParsedQuantity
                              OR F.UnitPrice <> C.ParsedPrice
                          )
                    """,
                    {"etl_run_id": etl_run_id},
                )

                if invalid_fact_rows:
                    raise RuntimeError(
                        f"{invalid_fact_rows} inserted Fact rows failed "
                        "post-insert value verification."
                    )

                loaded_count = len(inserted_raw_ids)
                print(f"Inserted Fact records: {loaded_count:,}")

                # 8. Verify rejected records were quarantined.
                missing_rejects = _scalar(
                    connection,
                    f"""
                        SELECT COUNT_BIG(*)
                        FROM #ClassifiedCandidates C
                        WHERE C.IsValid = 0
                          AND NOT EXISTS
                          (
                              SELECT 1
                              FROM {REJECT_TABLE} R
                              WHERE R.ETLRunID = :etl_run_id
                                AND R.RawRecordID = C.RawRecordID
                          )
                    """,
                    {"etl_run_id": etl_run_id},
                )

                if missing_rejects:
                    raise RuntimeError(
                        f"{missing_rejects} rejected candidates were not "
                        "written to quarantine."
                    )

                run_status, run_outcome = _classify_fact_outcome(
                    candidate_count,
                    loaded_count,
                    rejected_count,
                )

            # Important:
            # Do not update ETLExecutionLog here.
            # The Orchestrator owns the overall ETL Run lifecycle.

        print("\n[5/5] Fact load verification: PASS")

        result_summary = {
            "etl_run_id": etl_run_id,
            "environment": PIPELINE_ENV,
            "candidate_count": candidate_count,
            "loaded_count": loaded_count,
            "rejected_count": rejected_count,
            "status": run_status,
            "outcome": run_outcome,
        }

        print("\n" + "=" * 68)
        print("INCREMENTAL FACT LOAD COMPLETED")
        print(f"ETL Run ID        : {etl_run_id}")
        print(f"Run status        : {run_status}")
        print(f"Candidate records : {candidate_count:,}")
        print(f"Loaded records    : {loaded_count:,}")
        print(f"Rejected records  : {rejected_count:,}")
        print(f"Fact outcome      : {run_outcome}")
        print("Transaction       : COMMITTED")
        print("ETL log ownership : ORCHESTRATOR")
        print("=" * 68)

        return result_summary

    except Exception as error:
        print("\n" + "=" * 68)
        print("INCREMENTAL FACT LOAD FAILED")
        print(f"ETL Run ID: {etl_run_id}")
        print("Processing transaction: ROLLED BACK")
        print(f"Error: {error}")
        print("=" * 68)
        raise


def main():
    parser = argparse.ArgumentParser(
        description="Incrementally load Fact Retail Transactions."
    )

    parser.add_argument(
        "--etl-run-id",
        required=True,
        help="Existing ETL Run ID in RUNNING status.",
    )

    args = parser.parse_args()
    load_incremental_fact(args.etl_run_id)


if __name__ == "__main__":
    main()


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


PIPELINE_NAME = "OnlineRetail_Incremental_Fact_Load"

# Keep this module TEST-only during the current refactoring phase.
if PIPELINE_ENV != "TEST":
    raise RuntimeError(
        "This Fact Load implementation is currently TEST-only. "
        "Set PIPELINE_ENV=TEST before running."
    )

REJECT_TABLE = f"{ETL_SCHEMA}.ETLRejectRecords"
LOG_TABLE = f"{ETL_SCHEMA}.ETLExecutionLog"
FACT_TABLE = f"{DW_SCHEMA}.FactRetailTransactions"



CREATE_CANDIDATES_SQL = f"""
DROP TABLE IF EXISTS #IncrementalCandidates;

;WITH RankedRecords AS
(
    SELECT
        R.RawRecordID,
        R.ETLRunID AS SourceETLRunID,
        R.InvoiceRaw,
        R.StockCodeRaw,
        R.DescriptionRaw,
        R.QuantityRaw,
        R.InvoiceDateRaw,
        R.PriceRaw,
        R.CustomerIDRaw,
        R.CountryRaw,
        ROW_NUMBER() OVER
        (
            PARTITION BY
                R.InvoiceRaw, R.StockCodeRaw, R.DescriptionRaw,
                R.QuantityRaw, R.InvoiceDateRaw, R.PriceRaw,
                R.CustomerIDRaw, R.CountryRaw
            ORDER BY R.RawRecordID
        ) AS RowNum
    FROM {STAGING_VIEW} AS R
    WHERE R.ETLRunID = :etl_run_id
)
SELECT
    R.RawRecordID,
    R.SourceETLRunID,
    R.InvoiceRaw,
    R.StockCodeRaw,
    R.DescriptionRaw,
    R.QuantityRaw,
    R.InvoiceDateRaw,
    R.PriceRaw,
    R.CustomerIDRaw,
    R.CountryRaw
INTO #IncrementalCandidates
FROM RankedRecords AS R
WHERE R.RowNum = 1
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
  -- Exclude business duplicates already represented in Fact.
  AND NOT EXISTS
  (
      SELECT 1
      FROM {FACT_TABLE} AS F
      INNER JOIN {DW_SCHEMA}.DimProductService AS FP
          ON FP.ProductKey = F.ProductKey
      INNER JOIN {DW_SCHEMA}.DimCustomer AS FC
          ON FC.CustomerKey = F.CustomerKey
      INNER JOIN {DW_SCHEMA}.DimCountry AS FCO
          ON FCO.CountryKey = F.CountryKey
      WHERE F.InvoiceNumber = R.InvoiceRaw
        AND F.InvoiceDate = TRY_CONVERT(DATETIME2(0), R.InvoiceDateRaw)
        AND F.Quantity = TRY_CONVERT(INT, R.QuantityRaw)
        AND F.UnitPrice = TRY_CONVERT(DECIMAL(18,4), R.PriceRaw)
        AND FP.StockCode = LTRIM(RTRIM(R.StockCodeRaw))
        AND ISNULL(FP.ProductDescription, '') =
            ISNULL(NULLIF(LTRIM(RTRIM(R.DescriptionRaw)), ''), '')
        AND ISNULL(FC.CustomerID, '') =
            ISNULL(NULLIF(LTRIM(RTRIM(R.CustomerIDRaw)), ''), '')
        AND FCO.CountryName = LTRIM(RTRIM(R.CountryRaw))
  );

CREATE UNIQUE CLUSTERED INDEX IX_IncrementalCandidates_RawRecordID
    ON #IncrementalCandidates(RawRecordID);
"""


CLASSIFY_CANDIDATES_SQL = f"""
DROP TABLE IF EXISTS #ClassifiedCandidates;

SELECT
    C.*,
    TRY_CONVERT(DATETIME2(0), C.InvoiceDateRaw) AS ParsedInvoiceDate,
    TRY_CONVERT(INT, C.QuantityRaw) AS ParsedQuantity,
    TRY_CONVERT(DECIMAL(18,4), C.PriceRaw) AS ParsedPrice,
    D.DateKey,
    P.ProductKey,
    COALESCE(CU.CustomerKey, 0) AS CustomerKey,
    CO.CountryKey,

    CASE WHEN NULLIF(LTRIM(RTRIM(C.InvoiceRaw)), '') IS NULL
         THEN 1 ELSE 0 END AS InvalidInvoice,
    CASE WHEN NULLIF(LTRIM(RTRIM(C.StockCodeRaw)), '') IS NULL
         THEN 1 ELSE 0 END AS InvalidStockCode,
    CASE WHEN TRY_CONVERT(DATETIME2(0), C.InvoiceDateRaw) IS NULL
         THEN 1 ELSE 0 END AS InvalidDate,
    CASE WHEN TRY_CONVERT(INT, C.QuantityRaw) IS NULL
         THEN 1 ELSE 0 END AS InvalidQuantity,
    CASE WHEN TRY_CONVERT(DECIMAL(18,4), C.PriceRaw) IS NULL
         THEN 1 ELSE 0 END AS InvalidPrice,
    CASE WHEN P.ProductKey IS NULL THEN 1 ELSE 0 END AS MissingProduct,
    CASE WHEN CO.CountryKey IS NULL THEN 1 ELSE 0 END AS MissingCountry,
    CASE WHEN D.DateKey IS NULL
              AND TRY_CONVERT(DATETIME2(0), C.InvoiceDateRaw) IS NOT NULL
         THEN 1 ELSE 0 END AS MissingDate
INTO #ClassifiedCandidates
FROM #IncrementalCandidates AS C
LEFT JOIN {DW_SCHEMA}.DimDate AS D
    ON D.FullDate = CAST(
        TRY_CONVERT(DATETIME2(0), C.InvoiceDateRaw) AS DATE
    )
LEFT JOIN {DW_SCHEMA}.DimProductService AS P
    ON P.StockCode = LTRIM(RTRIM(C.StockCodeRaw))
LEFT JOIN {DW_SCHEMA}.DimCustomer AS CU
    ON CU.CustomerID = NULLIF(LTRIM(RTRIM(C.CustomerIDRaw)), '')
LEFT JOIN {DW_SCHEMA}.DimCountry AS CO
    ON CO.CountryName = LTRIM(RTRIM(C.CountryRaw));

ALTER TABLE #ClassifiedCandidates
ADD IsValid BIT NOT NULL
    CONSTRAINT DF_ClassifiedCandidates_IsValid DEFAULT (1);

UPDATE #ClassifiedCandidates
SET IsValid =
    CASE
        WHEN InvalidInvoice = 1
          OR InvalidStockCode = 1
          OR InvalidDate = 1
          OR InvalidQuantity = 1
          OR InvalidPrice = 1
          OR MissingDate = 1
          OR MissingProduct = 1
          OR MissingCountry = 1
        THEN 0 ELSE 1
    END;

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
        WHEN C.MissingDate = 1 THEN 'DQ_DATE_MAPPING'
        WHEN C.MissingProduct = 1 THEN 'DQ_PRODUCT_MAP'
        WHEN C.MissingCountry = 1 THEN 'DQ_COUNTRY_MAP'
        ELSE 'DQ_VALIDATION'
    END,
    N'Candidate failed one or more pre-load validation rules.',
    (
        SELECT
            C.InvalidInvoice AS invalid_invoice,
            C.InvalidStockCode AS invalid_stock_code,
            C.InvalidDate AS invalid_date,
            C.InvalidQuantity AS invalid_quantity,
            C.InvalidPrice AS invalid_price,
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
                    WHERE ETLRunID = :etl_run_id
                """),
                {"etl_run_id": etl_run_id},
            ).scalar_one_or_none()

            if run_status not in ("RUNNING", "SUCCESS"):
                raise ValueError(
                    "ETL Run does not exist or is not in an allowed status. "
                    f"Current status: {run_status}"
                )

            # 2. Find candidates belonging only to this ETL Run.
            print("\n[1/5] Finding incremental candidates...")

            candidate_sql = CREATE_CANDIDATES_SQL.replace(
                ":etl_run_id",
                f"'{etl_run_id}'",
            )

            connection.exec_driver_sql(candidate_sql)

            candidate_count = _scalar(
                connection,
                "SELECT COUNT_BIG(*) FROM #IncrementalCandidates",
            )

            print(f"Candidate records: {candidate_count:,}")

            # 3. Validate UNKNOWN customer dimension.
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

            if candidate_count == 0:
                run_status = "SUCCESS"
                print("No new records to process.")

            else:
                # 4. Classify candidates.
                print("\n[2/5] Classifying candidates...")

                connection.execute(text(CLASSIFY_CANDIDATES_SQL))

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
                            SUM(CASE WHEN MissingDate = 1 THEN 1 ELSE 0 END)
                                AS MissingDateMappings,
                            SUM(CASE WHEN MissingProduct = 1 THEN 1 ELSE 0 END)
                                AS MissingProductMappings,
                            SUM(CASE WHEN MissingCountry = 1 THEN 1 ELSE 0 END)
                                AS MissingCountryMappings
                        FROM #ClassifiedCandidates
                    """)
                ).mappings().one()

                rejected_count = int(summary["RejectedRecords"] or 0)

                print(f"Valid records: {summary['ValidRecords'] or 0:,}")
                print(f"Rejected records: {rejected_count:,}")
                print(f"Invalid dates: {summary['InvalidDates'] or 0:,}")
                print(
                    f"Invalid quantities: "
                    f"{summary['InvalidQuantities'] or 0:,}"
                )
                print(f"Invalid prices: {summary['InvalidPrices'] or 0:,}")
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

                result = connection.execute(
                    text(INSERT_FACT_SQL),
                    {"etl_run_id": etl_run_id},
                )

                loaded_count = max(result.rowcount or 0, 0)

                print(f"Inserted Fact records: {loaded_count:,}")

                # 7. Verify valid records were inserted.
                missing_valid = _scalar(
                    connection,
                    f"""
                        SELECT COUNT_BIG(*)
                        FROM #ClassifiedCandidates C
                        WHERE C.IsValid = 1
                          AND NOT EXISTS
                          (
                              SELECT 1
                              FROM {FACT_TABLE} F
                              WHERE F.RawRecordID = C.RawRecordID
                          )
                    """,
                )

                if missing_valid:
                    raise RuntimeError(
                        f"{missing_valid} valid candidates were not inserted."
                    )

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

                # Preserve the existing result classification.
                if rejected_count and loaded_count:
                    run_status = "PARTIAL_SUCCESS"
                elif rejected_count:
                    run_status = "FAILED"
                else:
                    run_status = "SUCCESS"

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
        }

        print("\n" + "=" * 68)
        print("INCREMENTAL FACT LOAD COMPLETED")
        print(f"ETL Run ID        : {etl_run_id}")
        print(f"Run status        : {run_status}")
        print(f"Candidate records : {candidate_count:,}")
        print(f"Loaded records    : {loaded_count:,}")
        print(f"Rejected records  : {rejected_count:,}")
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
        help="Existing ETL Run ID in RUNNING or SUCCESS status.",
    )

    args = parser.parse_args()
    load_incremental_fact(args.etl_run_id)


if __name__ == "__main__":
    main()

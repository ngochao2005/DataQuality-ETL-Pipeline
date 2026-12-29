import argparse
from uuid import UUID

from sqlalchemy import text

from src.database import engine

from src.config import (
    PIPELINE_ENV,
    STAGING_VIEW,
    DW_SCHEMA,
    ETL_SCHEMA,
)


PIPELINE_NAME = "OnlineRetail_Incremental_Dimension_Load"


# ============================================================
# INCREMENTAL DIMENSION LOAD SQL
# ============================================================

LOAD_DIMENSIONS_SQL_TEMPLATE = r"""
SET DATEFIRST 7;

------------------------------------------------------------
-- 1. LOAD DIMDATE
------------------------------------------------------------

DECLARE @StartDate DATE;
DECLARE @EndDate DATE;

SELECT
    @StartDate = MIN(TRY_CONVERT(DATE, InvoiceDateRaw)),
    @EndDate = MAX(TRY_CONVERT(DATE, InvoiceDateRaw))
FROM {staging_view}
WHERE TRY_CONVERT(DATE, InvoiceDateRaw) IS NOT NULL
  {date_source_scope};

IF @StartDate IS NOT NULL AND @EndDate IS NOT NULL
BEGIN
    ;WITH DateSequence AS (
        SELECT @StartDate AS FullDate

        UNION ALL

        SELECT DATEADD(DAY, 1, FullDate)
        FROM DateSequence
        WHERE FullDate < @EndDate
    )
    INSERT INTO {dw_schema}.DimDate (
        DateKey,
        FullDate,
        Day,
        Month,
        MonthName,
        Quarter,
        Year,
        WeekOfYear,
        DayOfWeek,
        DayName,
        IsWeekend
    )
    SELECT
        YEAR(FullDate) * 10000
            + MONTH(FullDate) * 100
            + DAY(FullDate),

        FullDate,
        DAY(FullDate),
        MONTH(FullDate),
        DATENAME(MONTH, FullDate),
        DATEPART(QUARTER, FullDate),
        YEAR(FullDate),
        DATEPART(WEEK, FullDate),
        DATEPART(WEEKDAY, FullDate),
        DATENAME(WEEKDAY, FullDate),

        CASE
            WHEN DATEPART(WEEKDAY, FullDate) IN (1, 7)
            THEN 1 ELSE 0
        END

    FROM DateSequence DS
    WHERE NOT EXISTS (
        SELECT 1
        FROM {dw_schema}.DimDate D
        WHERE D.FullDate = DS.FullDate
    )
    OPTION (MAXRECURSION 0);
END;


------------------------------------------------------------
-- 2. LOAD DIMCOUNTRY
------------------------------------------------------------

INSERT INTO {dw_schema}.DimCountry (
    CountryName
)
SELECT DISTINCT
    LTRIM(RTRIM(R.CountryRaw))
FROM {staging_view} R
WHERE R.CountryRaw IS NOT NULL
  AND LTRIM(RTRIM(R.CountryRaw)) <> ''
  {country_source_scope}
  AND NOT EXISTS (
      SELECT 1
      FROM {dw_schema}.DimCountry D
      WHERE D.CountryName = LTRIM(RTRIM(R.CountryRaw))
  );


------------------------------------------------------------
-- 3. LOAD DIMCUSTOMER
------------------------------------------------------------

INSERT INTO {dw_schema}.DimCustomer (
    CustomerID,
    IsUnknown
)
SELECT DISTINCT
    LTRIM(RTRIM(R.CustomerIDRaw)),
    0
FROM {staging_view} R
WHERE R.CustomerIDRaw IS NOT NULL
  AND LTRIM(RTRIM(R.CustomerIDRaw)) <> ''
  {customer_source_scope}
  AND NOT EXISTS (
      SELECT 1
      FROM {dw_schema}.DimCustomer D
      WHERE D.CustomerID = LTRIM(RTRIM(R.CustomerIDRaw))
  );


------------------------------------------------------------
-- 4. LOAD DIMPRODUCTSERVICE
-- Preserve the original Query ID 168 classification rules.
-- Deduplicate across all source records.
------------------------------------------------------------

;WITH RankedRecords AS (
    SELECT
        RawRecordID,
        InvoiceRaw,
        StockCodeRaw,
        DescriptionRaw,
        QuantityRaw,
        InvoiceDateRaw,
        PriceRaw,
        CustomerIDRaw,
        CountryRaw,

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
        ) AS RowNum

    FROM {staging_view}
    {product_source_scope}
),

UniqueRecords AS (
    SELECT
        LTRIM(RTRIM(StockCodeRaw)) AS StockCode,
        NULLIF(LTRIM(RTRIM(DescriptionRaw)), '') AS Description

    FROM RankedRecords
    WHERE RowNum = 1
      AND StockCodeRaw IS NOT NULL
      AND LTRIM(RTRIM(StockCodeRaw)) <> ''
),

DescriptionCounts AS (
    SELECT
        StockCode,
        Description,
        COUNT_BIG(*) AS DescriptionFrequency

    FROM UniqueRecords

    WHERE Description IS NOT NULL
      AND Description <> '?'

      AND LOWER(Description) NOT IN (
          'damaged',
          'damages',
          'smashed',
          'faulty',
          'cracked',
          'missing',
          'crushed ctn',
          'broken, uneven bottom',
          'wonky bottom/broken'
      )

      AND LOWER(Description) NOT LIKE '%wrongly marked%'
      AND LOWER(Description) NOT LIKE '%mixed%'

    GROUP BY
        StockCode,
        Description
),

RankedDescriptions AS (
    SELECT
        StockCode,
        Description,

        ROW_NUMBER() OVER (
            PARTITION BY StockCode
            ORDER BY
                DescriptionFrequency DESC,
                Description ASC
        ) AS DescriptionRank

    FROM DescriptionCounts
),

ProductBase AS (
    SELECT
        U.StockCode,

        MAX(
            CASE
                WHEN D.DescriptionRank = 1
                THEN D.Description
            END
        ) AS ProductDescription

    FROM (
        SELECT DISTINCT StockCode
        FROM UniqueRecords
    ) U

    LEFT JOIN RankedDescriptions D
        ON U.StockCode = D.StockCode

    GROUP BY U.StockCode
),

ClassifiedProducts AS (
    SELECT
        StockCode,
        ProductDescription,

        CASE
            WHEN StockCode IN ('POST', 'DOT')
                THEN 'SHIPPING'

            WHEN StockCode = 'M'
                THEN 'MANUAL_ADJUSTMENT'

            WHEN StockCode = 'D'
                THEN 'DISCOUNT'

            WHEN StockCode = 'S'
                THEN 'SAMPLE'

            WHEN StockCode = 'BANK CHARGES'
                THEN 'FINANCIAL_CHARGE'

            WHEN StockCode = 'ADJUST'
                THEN 'MANUAL_ADJUSTMENT'

            WHEN StockCode = 'AMAZONFEE'
                THEN 'PLATFORM_FEE'

            WHEN StockCode = 'CRUK'
                THEN 'COMMISSION'

            WHEN StockCode = 'B'
                THEN 'BAD_DEBT_ADJUSTMENT'

            WHEN StockCode IN ('DCGSLBOY', 'DCGSLGIRL', 'GIFT')
                 AND ProductDescription IS NULL
                THEN 'UNKNOWN'

            ELSE 'PRODUCT'
        END AS ProductType

    FROM ProductBase
)

INSERT INTO {dw_schema}.DimProductService (
    StockCode,
    ProductDescription,
    ProductType,
    IsSpecialItem,
    IsDescriptionMissing,
    IsActive
)
SELECT
    C.StockCode,
    C.ProductDescription,
    C.ProductType,

    CASE
        WHEN C.ProductType = 'PRODUCT' THEN 0
        ELSE 1
    END,

    CASE
        WHEN C.ProductDescription IS NULL THEN 1
        ELSE 0
    END,

    1

FROM ClassifiedProducts C

WHERE NOT EXISTS (
    SELECT 1
    FROM {dw_schema}.DimProductService D
    WHERE D.StockCode = C.StockCode
);
"""


# ============================================================
# APPLY ENVIRONMENT CONFIGURATION
# ============================================================

# STAGING_VIEW and DW_SCHEMA come from src/config.py.
# Their values are restricted to the predefined environments.

LOAD_DIMENSIONS_SQL_TEMPLATE = (
    LOAD_DIMENSIONS_SQL_TEMPLATE
    .replace("{staging_view}", STAGING_VIEW)
    .replace("{dw_schema}", DW_SCHEMA)
)


def _build_load_dimensions_sql(source_run_id: str | None = None) -> str:
    """Build dimension SQL with an optional filter on every source scan."""

    if source_run_id is None:
        date_source_scope = ""
        country_source_scope = ""
        customer_source_scope = ""
        product_source_scope = ""
    else:
        date_source_scope = "AND ETLRunID = :source_run_id"
        country_source_scope = "AND R.ETLRunID = :source_run_id"
        customer_source_scope = "AND R.ETLRunID = :source_run_id"
        product_source_scope = "WHERE ETLRunID = :source_run_id"

    return LOAD_DIMENSIONS_SQL_TEMPLATE.format(
        date_source_scope=date_source_scope,
        country_source_scope=country_source_scope,
        customer_source_scope=customer_source_scope,
        product_source_scope=product_source_scope,
    )


LOAD_DIMENSIONS_SQL = _build_load_dimensions_sql()


# ============================================================
# INCREMENTAL DIMENSION LOAD FUNCTION
# ============================================================


def load_dimensions_incremental(
    etl_run_id: str,
    *,
    source_run_id: str | None = None,
) -> dict:
    """
    Incrementally load all dimensions from the configured
    staging view.

    The ETL Run ID is used to validate the triggering ETL run.
    Dimension loading reads the complete staging view to ensure
    previously unprocessed records are not missed.
    """

    try:
        etl_run_id = str(UUID(etl_run_id))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Invalid ETL Run ID.")

    if source_run_id is not None:
        if PIPELINE_ENV != "TEST":
            raise ValueError(
                "Source-run scoped dimension loading is TEST-only."
            )
        try:
            source_run_id = str(UUID(source_run_id))
        except (ValueError, TypeError, AttributeError):
            raise ValueError("Invalid source ETL Run ID.")
        if source_run_id != etl_run_id:
            raise ValueError(
                "A scoped dimension load must use its own ETL Run ID."
            )

    print("=" * 65)
    print("INCREMENTAL DIMENSION LOAD")
    print(f"Environment: {PIPELINE_ENV}")
    print(f"ETL Run ID: {etl_run_id}")
    print(f"Staging source: {STAGING_VIEW}")
    print(f"Data Warehouse schema: {DW_SCHEMA}")
    print("=" * 65)

    dimension_count_sql = f"""
        SELECT
            (SELECT COUNT_BIG(*) FROM {DW_SCHEMA}.DimDate)
                AS DateCount,

            (SELECT COUNT_BIG(*) FROM {DW_SCHEMA}.DimProductService)
                AS ProductCount,

            (SELECT COUNT_BIG(*) FROM {DW_SCHEMA}.DimCustomer)
                AS CustomerCount,

            (SELECT COUNT_BIG(*) FROM {DW_SCHEMA}.DimCountry)
                AS CountryCount
    """

    unknown_customer_sql = f"""
        SELECT COUNT_BIG(*)
        FROM {DW_SCHEMA}.DimCustomer
        WHERE CustomerKey = 0
          AND IsUnknown = 1
    """

    etl_log_table = f"{ETL_SCHEMA}.ETLExecutionLog"

    try:
        with engine.begin() as connection:

            # ------------------------------------------------
            # 1. VALIDATE ETL RUN
            # ------------------------------------------------

            run_exists = connection.execute(
                text(f"""
                    SELECT COUNT(*)
                    FROM {etl_log_table} WITH (UPDLOCK, HOLDLOCK)
                    WHERE ETLRunID = :etl_run_id
                      AND RunStatus = 'RUNNING'
                """),
                {"etl_run_id": etl_run_id},
            ).scalar_one()

            if run_exists == 0:
                raise ValueError(
                    "Dimension loading requires an ETL run in RUNNING status."
                )

            # ------------------------------------------------
            # 2. COUNT BEFORE LOADING
            # ------------------------------------------------

            before = connection.execute(
                text(dimension_count_sql)
            ).mappings().one()

            print("\nDimension records before loading:")
            print(f"DimDate:            {before['DateCount']:,}")
            print(f"DimProductService:  {before['ProductCount']:,}")
            print(f"DimCustomer:        {before['CustomerCount']:,}")
            print(f"DimCountry:         {before['CountryCount']:,}")

            # ------------------------------------------------
            # 3. INCREMENTAL DIMENSION LOAD
            # ------------------------------------------------

            print("\nLoading new dimension records...")

            connection.execute(
                text(_build_load_dimensions_sql(source_run_id)),
                (
                    {"source_run_id": source_run_id}
                    if source_run_id is not None
                    else {}
                ),
            )

            # ------------------------------------------------
            # 4. COUNT AFTER LOADING
            # ------------------------------------------------

            after = connection.execute(
                text(dimension_count_sql)
            ).mappings().one()

            inserted = {
                "DimDate": (
                    after["DateCount"] - before["DateCount"]
                ),
                "DimProductService": (
                    after["ProductCount"] - before["ProductCount"]
                ),
                "DimCustomer": (
                    after["CustomerCount"] - before["CustomerCount"]
                ),
                "DimCountry": (
                    after["CountryCount"] - before["CountryCount"]
                ),
            }

            print("\nNew records inserted:")

            for dimension, count in inserted.items():
                print(f"{dimension}: {count:,}")

            # ------------------------------------------------
            # 5. VALIDATE UNKNOWN CUSTOMER
            # ------------------------------------------------

            unknown_count = connection.execute(
                text(unknown_customer_sql)
            ).scalar_one()

            if unknown_count != 1:
                raise RuntimeError(
                    "UNKNOWN customer record is missing "
                    "or duplicated."
                )

            print("\nUNKNOWN customer validation: PASS")

        # Transaction committed successfully.

        summary = {
            "etl_run_id": etl_run_id,
            "environment": PIPELINE_ENV,
            "dimensions": inserted,
            "status": "SUCCESS",
        }

        print("\n" + "=" * 65)
        print("INCREMENTAL DIMENSION LOAD SUCCESS")
        print(f"Environment: {PIPELINE_ENV}")
        print("Transaction: COMMITTED")
        print("=" * 65)

        return summary

    except Exception as error:
        print("\n" + "=" * 65)
        print("INCREMENTAL DIMENSION LOAD FAILED")
        print("Transaction: ROLLED BACK")
        print("Error:", str(error))
        raise


# ============================================================
# COMMAND LINE INTERFACE
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="Incrementally load Data Warehouse dimensions."
    )

    parser.add_argument(
        "--etl-run-id",
        required=True,
        help="Successful ETL Run ID.",
    )

    args = parser.parse_args()

    load_dimensions_incremental(args.etl_run_id)


if __name__ == "__main__":
    main()


from __future__ import annotations

import uuid

from sqlalchemy import text

from src.config import PIPELINE_ENV, DW_SCHEMA
from src.database import engine


# This reprocessing workflow is intentionally isolated from Production.
if PIPELINE_ENV != "TEST" or DW_SCHEMA != "dw_test":
    raise RuntimeError(
        "Rejected-record reprocessing is TEST-only. "
        'Set $env:PIPELINE_ENV = "TEST" before running.'
    )

ETL_SCHEMA = "etl_test"
RAW_TABLE = "staging_test.RawRetailTransactions"
REJECT_TABLE = "etl_test.ETLRejectRecords"
CORRECTION_TABLE = "etl_test.ETLRejectCorrections"
LOG_TABLE = "etl_test.ETLExecutionLog"
FACT_TABLE = f"{DW_SCHEMA}.FactRetailTransactions"

PIPELINE_NAME = "OnlineRetail_Reject_Reprocessing"


CREATE_CANDIDATES_SQL = f"""
DROP TABLE IF EXISTS #ReprocessCandidates;

SELECT
    R.RejectRecordID,
    R.RawRecordID,
    S.ETLRunID AS SourceETLRunID,

    COALESCE(C.CorrectedInvoiceRaw, S.InvoiceRaw) AS InvoiceRaw,
    COALESCE(C.CorrectedStockCodeRaw, S.StockCodeRaw) AS StockCodeRaw,
    COALESCE(C.CorrectedDescriptionRaw, S.DescriptionRaw) AS DescriptionRaw,
    COALESCE(C.CorrectedQuantityRaw, S.QuantityRaw) AS QuantityRaw,
    COALESCE(C.CorrectedInvoiceDateRaw, S.InvoiceDateRaw) AS InvoiceDateRaw,
    COALESCE(C.CorrectedPriceRaw, S.PriceRaw) AS PriceRaw,
    COALESCE(C.CorrectedCustomerIDRaw, S.CustomerIDRaw) AS CustomerIDRaw,
    COALESCE(C.CorrectedCountryRaw, S.CountryRaw) AS CountryRaw,

    C.CorrectionID,
    C.CorrectionStatus
INTO #ReprocessCandidates
FROM {REJECT_TABLE} AS R
INNER JOIN {RAW_TABLE} AS S
    ON S.RawRecordID = R.RawRecordID
OUTER APPLY
(
    SELECT TOP (1) EC.*
    FROM {CORRECTION_TABLE} AS EC
    WHERE EC.RejectRecordID = R.RejectRecordID
      AND EC.CorrectionStatus = 'APPROVED'
    ORDER BY EC.CorrectionID DESC
) AS C
WHERE R.RejectStatus = 'READY_FOR_REPROCESS';

CREATE UNIQUE CLUSTERED INDEX IX_ReprocessCandidates_RawRecordID
    ON #ReprocessCandidates(RawRecordID);
"""


CLASSIFY_CANDIDATES_SQL = f"""
DROP TABLE IF EXISTS #ClassifiedReprocessCandidates;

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
    CASE WHEN D.DateKey IS NULL THEN 1 ELSE 0 END AS MissingDate,
    CASE WHEN P.ProductKey IS NULL THEN 1 ELSE 0 END AS MissingProduct,
    CASE WHEN CO.CountryKey IS NULL THEN 1 ELSE 0 END AS MissingCountry,

    CASE WHEN F.RawRecordID IS NOT NULL THEN 1 ELSE 0 END AS AlreadyInFact
INTO #ClassifiedReprocessCandidates
FROM #ReprocessCandidates AS C
LEFT JOIN {DW_SCHEMA}.DimDate AS D
    ON D.FullDate = CAST(
        TRY_CONVERT(DATETIME2(0), C.InvoiceDateRaw) AS DATE
    )
LEFT JOIN {DW_SCHEMA}.DimProductService AS P
    ON P.StockCode = LTRIM(RTRIM(C.StockCodeRaw))
   AND P.IsActive = 1
LEFT JOIN {DW_SCHEMA}.DimCustomer AS CU
    ON CU.CustomerID = NULLIF(LTRIM(RTRIM(C.CustomerIDRaw)), '')
LEFT JOIN {DW_SCHEMA}.DimCountry AS CO
    ON CO.CountryName = LTRIM(RTRIM(C.CountryRaw))
LEFT JOIN {FACT_TABLE} AS F
    ON F.RawRecordID = C.RawRecordID;

ALTER TABLE #ClassifiedReprocessCandidates
ADD IsValid BIT NOT NULL
    CONSTRAINT DF_ClassifiedReprocessCandidates_IsValid DEFAULT (1);

UPDATE #ClassifiedReprocessCandidates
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

CREATE UNIQUE CLUSTERED INDEX IX_ClassifiedReprocessCandidates_RawRecordID
    ON #ClassifiedReprocessCandidates(RawRecordID);
"""


INSERT_FACT_SQL = f"""
INSERT INTO {FACT_TABLE}
(
    DateKey,
    ProductKey,
    CustomerKey,
    CountryKey,
    RawRecordID,
    ETLRunID,
    InvoiceNumber,
    InvoiceDate,
    Quantity,
    UnitPrice,
    TransactionType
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
FROM #ClassifiedReprocessCandidates AS C
WHERE C.IsValid = 1
  AND C.AlreadyInFact = 0
  AND NOT EXISTS
  (
      SELECT 1
      FROM {FACT_TABLE} AS F WITH (UPDLOCK, HOLDLOCK)
      WHERE F.RawRecordID = C.RawRecordID
  );
"""


def _scalar(connection, sql: str, params: dict | None = None) -> int:
    return int(connection.execute(text(sql), params or {}).scalar_one())


def reprocess_rejected_records() -> None:
    etl_run_id = str(uuid.uuid4())
    candidate_count = 0
    loaded_count = 0
    already_loaded_count = 0

    print("=" * 72)
    print("REJECTED RECORD REPROCESSING")
    print(f"Environment : {PIPELINE_ENV}")
    print(f"DW schema   : {DW_SCHEMA}")
    print(f"ETL Run ID  : {etl_run_id}")
    print("=" * 72)

    # Persist the run record separately so it remains auditable after rollback.
    with engine.begin() as connection:
        connection.execute(
            text(f"""
                INSERT INTO {LOG_TABLE}
                    (ETLRunID, PipelineName, RunStatus)
                VALUES
                    (:etl_run_id, :pipeline_name, 'RUNNING')
            """),
            {
                "etl_run_id": etl_run_id,
                "pipeline_name": PIPELINE_NAME,
            },
        )

    try:
        # Fact insert + lifecycle updates + log completion are atomic.
        with engine.begin() as connection:
            print("\n[1/5] Finding approved records ready for reprocessing...")
            connection.execute(text(CREATE_CANDIDATES_SQL))
            candidate_count = _scalar(
                connection,
                "SELECT COUNT_BIG(*) FROM #ReprocessCandidates",
            )
            print(f"Ready records: {candidate_count:,}")

            if candidate_count == 0:
                connection.execute(
                    text(f"""
                        UPDATE {LOG_TABLE}
                        SET EndTime = SYSUTCDATETIME(),
                            RunStatus = 'SUCCESS',
                            SourceRecordCount = 0,
                            LoadedRecordCount = 0,
                            RejectedRecordCount = 0,
                            ErrorMessage = NULL
                        WHERE ETLRunID = :etl_run_id
                    """),
                    {"etl_run_id": etl_run_id},
                )
                print("No records are ready. Nothing to reprocess.")
                run_status = "SUCCESS"
            else:
                print("\n[2/5] Revalidating corrected data and dimension mappings...")
                connection.execute(text(CLASSIFY_CANDIDATES_SQL))

                summary = connection.execute(
                    text("""
                        SELECT
                            COUNT_BIG(*) AS TotalRecords,
                            SUM(CASE WHEN IsValid = 1 THEN 1 ELSE 0 END) AS ValidRecords,
                            SUM(CASE WHEN IsValid = 0 THEN 1 ELSE 0 END) AS InvalidRecords,
                            SUM(CASE WHEN AlreadyInFact = 1 THEN 1 ELSE 0 END) AS AlreadyInFact
                        FROM #ClassifiedReprocessCandidates
                    """)
                ).mappings().one()

                valid_count = int(summary["ValidRecords"] or 0)
                invalid_count = int(summary["InvalidRecords"] or 0)
                already_loaded_count = int(summary["AlreadyInFact"] or 0)

                print(f"Valid records       : {valid_count:,}")
                print(f"Invalid records     : {invalid_count:,}")
                print(f"Already in Fact     : {already_loaded_count:,}")

                if invalid_count:
                    details = connection.execute(
                        text("""
                            SELECT
                                RawRecordID,
                                InvalidInvoice,
                                InvalidStockCode,
                                InvalidDate,
                                InvalidQuantity,
                                InvalidPrice,
                                MissingDate,
                                MissingProduct,
                                MissingCountry
                            FROM #ClassifiedReprocessCandidates
                            WHERE IsValid = 0
                            ORDER BY RawRecordID
                        """)
                    ).mappings().all()

                    raise RuntimeError(
                        "Reprocessing validation failed. "
                        f"Invalid record details: {[dict(row) for row in details]}"
                    )

                # Guard the UNKNOWN customer member before loading.
                unknown_count = _scalar(
                    connection,
                    f"""
                        SELECT COUNT_BIG(*)
                        FROM {DW_SCHEMA}.DimCustomer
                        WHERE CustomerKey = 0 AND IsUnknown = 1
                    """,
                )
                if unknown_count != 1:
                    raise RuntimeError(
                        "DimCustomer must contain exactly one UNKNOWN "
                        "customer with CustomerKey = 0."
                    )

                print("\n[3/5] Inserting valid records into Fact...")
                result = connection.execute(
                    text(INSERT_FACT_SQL),
                    {"etl_run_id": etl_run_id},
                )
                loaded_count = max(result.rowcount or 0, 0)
                print(f"New Fact records inserted: {loaded_count:,}")

                # Confirm every ready RawRecordID is represented in Fact.
                missing_fact = _scalar(
                    connection,
                    f"""
                        SELECT COUNT_BIG(*)
                        FROM #ClassifiedReprocessCandidates C
                        WHERE NOT EXISTS
                        (
                            SELECT 1
                            FROM {FACT_TABLE} F
                            WHERE F.RawRecordID = C.RawRecordID
                        )
                    """,
                )
                if missing_fact:
                    raise RuntimeError(
                        f"{missing_fact} reprocessed records are missing from Fact."
                    )

                print("\n[4/5] Updating Reject and Correction lifecycle...")
                connection.execute(
                    text(f"""
                        UPDATE R
                        SET RejectStatus = 'RESOLVED',
                            ResolvedAt = SYSUTCDATETIME(),
                            ReprocessedETLRunID = :etl_run_id,
                            ResolutionNotes =
                                CASE
                                    WHEN NULLIF(R.ResolutionNotes, '') IS NULL
                                    THEN N'Reprocessed successfully.'
                                    ELSE R.ResolutionNotes + N' Reprocessed successfully.'
                                END
                        FROM {REJECT_TABLE} R
                        INNER JOIN #ClassifiedReprocessCandidates C
                            ON C.RejectRecordID = R.RejectRecordID
                        WHERE R.RejectStatus = 'READY_FOR_REPROCESS';
                    """),
                    {"etl_run_id": etl_run_id},
                )

                connection.execute(
                    text(f"""
                        UPDATE EC
                        SET CorrectionStatus = 'APPLIED',
                            AppliedAt = SYSUTCDATETIME()
                        FROM {CORRECTION_TABLE} EC
                        INNER JOIN #ClassifiedReprocessCandidates C
                            ON C.CorrectionID = EC.CorrectionID
                        WHERE EC.CorrectionStatus = 'APPROVED';
                    """)
                )

                unresolved_count = _scalar(
                    connection,
                    f"""
                        SELECT COUNT_BIG(*)
                        FROM {REJECT_TABLE} R
                        INNER JOIN #ClassifiedReprocessCandidates C
                            ON C.RejectRecordID = R.RejectRecordID
                        WHERE R.RejectStatus <> 'RESOLVED'
                           OR R.ReprocessedETLRunID <> :etl_run_id
                    """,
                    {"etl_run_id": etl_run_id},
                )
                if unresolved_count:
                    raise RuntimeError(
                        f"{unresolved_count} Reject records were not resolved."
                    )

                run_status = "SUCCESS"
                connection.execute(
                    text(f"""
                        UPDATE {LOG_TABLE}
                        SET EndTime = SYSUTCDATETIME(),
                            RunStatus = :status,
                            SourceRecordCount = :source_count,
                            LoadedRecordCount = :loaded_count,
                            RejectedRecordCount = 0,
                            ErrorMessage = NULL
                        WHERE ETLRunID = :etl_run_id
                    """),
                    {
                        "status": run_status,
                        "source_count": candidate_count,
                        "loaded_count": loaded_count,
                        "etl_run_id": etl_run_id,
                    },
                )

        print("\n" + "=" * 72)
        print("REPROCESSING COMPLETED")
        print(f"ETL Run ID              : {etl_run_id}")
        print(f"Run status              : {run_status}")
        print(f"Ready records           : {candidate_count:,}")
        print(f"New Fact records        : {loaded_count:,}")
        print(f"Already present in Fact : {already_loaded_count:,}")
        print("Rejected records        : 0")
        print("Transaction             : COMMITTED")
        print("=" * 72)

    except Exception as error:
        # The processing transaction rolls back; the RUNNING log remains.
        with engine.begin() as connection:
            connection.execute(
                text(f"""
                    UPDATE {LOG_TABLE}
                    SET EndTime = SYSUTCDATETIME(),
                        RunStatus = 'FAILED',
                        SourceRecordCount = :source_count,
                        LoadedRecordCount = 0,
                        RejectedRecordCount = 0,
                        ErrorMessage = :error_message
                    WHERE ETLRunID = :etl_run_id
                """),
                {
                    "source_count": candidate_count,
                    "error_message": str(error)[:4000],
                    "etl_run_id": etl_run_id,
                },
            )

        print("\n" + "=" * 72)
        print("REPROCESSING FAILED")
        print(f"ETL Run ID: {etl_run_id}")
        print("Processing transaction: ROLLED BACK")
        print(f"Error: {error}")
        print("=" * 72)
        raise


if __name__ == "__main__":
    reprocess_rejected_records()

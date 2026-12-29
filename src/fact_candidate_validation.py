"""Shared TEST fact-candidate classification SQL.

The incremental reprocessor and correction approver use the same parsing,
dimension mapping, and required-field predicates. Candidate source names are
internal constants, never caller input.
"""

from __future__ import annotations


FACT_TABLE = "dw_test.FactRetailTransactions"
_ALLOWED_CANDIDATE_SOURCES = {"#ReprocessCandidates", "#ApprovalCandidate", "#IncrementalCandidates"}
_ALLOWED_DW_SCHEMAS = {"dw", "dw_test"}


def candidate_classification_select(candidate_source: str, dw_schema: str = "dw_test") -> str:
    if candidate_source not in _ALLOWED_CANDIDATE_SOURCES:
        raise ValueError("Unsupported internal candidate source.")
    if dw_schema not in _ALLOWED_DW_SCHEMAS:
        raise ValueError("Unsupported internal warehouse schema.")

    fact_table = f"{dw_schema}.FactRetailTransactions"

    return f"""
SELECT
    C.*,
    TRY_CONVERT(DATETIME2(0), C.InvoiceDateRaw) AS ParsedInvoiceDate,
    TRY_CONVERT(INT, C.QuantityRaw) AS ParsedQuantity,
    TRY_CONVERT(DECIMAL(18,4), C.PriceRaw) AS ParsedPrice,
    D.DateKey,
    P.ProductKey,
    COALESCE(CU.CustomerKey, 0) AS CustomerKey,
    CO.CountryKey,
    CASE WHEN NULLIF(LTRIM(RTRIM(C.InvoiceRaw)), '') IS NULL THEN 1 ELSE 0 END AS InvalidInvoice,
    CASE WHEN NULLIF(LTRIM(RTRIM(C.StockCodeRaw)), '') IS NULL THEN 1 ELSE 0 END AS InvalidStockCode,
    CASE WHEN TRY_CONVERT(DATETIME2(0), C.InvoiceDateRaw) IS NULL THEN 1 ELSE 0 END AS InvalidDate,
    CASE WHEN TRY_CONVERT(INT, C.QuantityRaw) IS NULL THEN 1 ELSE 0 END AS InvalidQuantity,
    CASE WHEN TRY_CONVERT(DECIMAL(18,4), C.PriceRaw) IS NULL THEN 1 ELSE 0 END AS InvalidPrice,
    CASE WHEN TRY_CONVERT(DECIMAL(18,4), C.PriceRaw) < 0 THEN 1 ELSE 0 END AS InvalidNegativePrice,
    CASE WHEN D.DateKey IS NULL THEN 1 ELSE 0 END AS MissingDate,
    CASE WHEN P.ProductKey IS NULL THEN 1 ELSE 0 END AS MissingProduct,
    CASE WHEN CO.CountryKey IS NULL THEN 1 ELSE 0 END AS MissingCountry,
    CASE WHEN F.RawRecordID IS NOT NULL THEN 1 ELSE 0 END AS AlreadyInFact,
    CASE
        WHEN NULLIF(LTRIM(RTRIM(C.InvoiceRaw)), '') IS NULL
          OR NULLIF(LTRIM(RTRIM(C.StockCodeRaw)), '') IS NULL
          OR TRY_CONVERT(DATETIME2(0), C.InvoiceDateRaw) IS NULL
          OR TRY_CONVERT(INT, C.QuantityRaw) IS NULL
          OR TRY_CONVERT(DECIMAL(18,4), C.PriceRaw) IS NULL
          OR TRY_CONVERT(DECIMAL(18,4), C.PriceRaw) < 0
          OR D.DateKey IS NULL OR P.ProductKey IS NULL OR CO.CountryKey IS NULL
        THEN CAST(0 AS bit) ELSE CAST(1 AS bit)
    END AS IsValid
FROM {candidate_source} AS C
LEFT JOIN {dw_schema}.DimDate AS D
    ON D.FullDate = CAST(TRY_CONVERT(DATETIME2(0), C.InvoiceDateRaw) AS DATE)
LEFT JOIN {dw_schema}.DimProductService AS P
    ON P.StockCode = LTRIM(RTRIM(C.StockCodeRaw))
   AND P.IsActive = 1
LEFT JOIN {dw_schema}.DimCustomer AS CU
    ON CU.CustomerID = NULLIF(LTRIM(RTRIM(C.CustomerIDRaw)), '')
LEFT JOIN {dw_schema}.DimCountry AS CO
    ON CO.CountryName = LTRIM(RTRIM(C.CountryRaw))
LEFT JOIN {fact_table} AS F WITH (UPDLOCK, HOLDLOCK)
    ON F.RawRecordID = C.RawRecordID
"""


UNKNOWN_CUSTOMER_SQL = """
SELECT COUNT_BIG(*)
FROM dw_test.DimCustomer
WHERE CustomerKey = 0 AND IsUnknown = 1
"""

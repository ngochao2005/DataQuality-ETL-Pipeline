
# Data Quality Rule Catalog

## 1. Mandatory Field Rules

| Rule ID | Field | Condition | Severity | Action |
|---|---|---|---|---|
| DQ001 | Invoice | Must not be NULL | Critical | REJECT |
| DQ002 | StockCode | Must not be NULL | Critical | REJECT |
| DQ003 | InvoiceDate | Must be a valid datetime | Critical | REJECT |
| DQ004 | Quantity | Must be a valid integer | Critical | REJECT |
| DQ005 | Country | Must not be NULL or blank | Warning | REVIEW |

## 2. Completeness Rules

| Rule ID | Field | Condition | Severity | Action |
|---|---|---|---|---|
| DQ006 | Customer ID | NULL is allowed | Warning | KEEP_WITH_WARNING |
| DQ007 | Description | NULL is allowed | Warning | KEEP_WITH_WARNING |

## 3. Business Rules

| Rule ID | Field | Condition | Classification | Action |
|---|---|---|---|---|
| DQ008 | Invoice | Starts with C | CANCELLATION | KEEP |
| DQ009 | Quantity | Negative and Invoice does not start with C | INVENTORY_ADJUSTMENT_CANDIDATE | REVIEW |
| DQ010 | Price | Equals zero | ZERO_PRICE_EXCEPTION | REVIEW |
| DQ011 | Price | Negative | NEGATIVE_PRICE_EXCEPTION | REVIEW |
| DQ012 | 8 original source columns | Identical exact-row values | DUPLICATE_EXCESS_RECORD | MARK_DUPLICATE |

## 4. Duplicate Rules

| Rule ID | Condition | Action |
|---|---|---|
| DQ012 | Identical records based on the 8 original staging columns | Mark excess records in `ETLDuplicateRecords`; retain the lowest `RawRecordID` |
| Source hash | The same file hash is already registered as `LOADED` | Skip ingestion |
| Fact `RawRecordID` | The raw record already exists in Fact | Prevent a second Fact insert |

Note:
- DQ013 and DQ014 are not implementation code IDs in the current modules.
- Duplicate detection and technical file idempotency are separate mechanisms.
- Preserve original source data in the staging layer.

## 5. Data Retention Policy

1. Preserve raw source data.
2. Do not discard cancellation transactions.
3. Retain missing Customer ID records with warnings.
4. Retain zero-price records for business review.
5. Separate rejected records from business exceptions.
6. Record every rule violation in the data quality results table.

## 6. Fact-load validation codes

The fact loader performs additional pre-load checks and uses the following reject codes:

| Reject code | Condition |
|---|---|
| DQ001-DQ004 | Invalid invoice, stock code, date or quantity already used in critical validation |
| DQ_PRICE_INVALID | Parsed price is invalid or missing |
| DQ_DATE_MAPPING | Invoice date is valid but no matching DimDate key exists |
| DQ_PRODUCT_MAP | Stock code has no matching DimProductService key |
| DQ_COUNTRY_MAP | Country name has no matching DimCountry key |
| DQ_VALIDATION | A fallback pre-load validation condition was not assigned to a more specific code |

These codes are fact-loader quarantine classifications, not duplicate detection or aggregated DQ rule codes.

DQ011 has two code-path effects: business-exception detection records negative-price exception details, and Fact candidate validation rejects a negative price from `FactRetailTransactions` using the DQ011 code. The source staging row remains available for review; it is not converted into an accepted Fact row.

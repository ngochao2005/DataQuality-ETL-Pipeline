# Data Dictionary

## Staging

### RawRetailTransactions

Stores raw source values and source lineage.

- `RawRecordID`: identity key for one staged source row.
- `SourceFileID`: source file registration.
- `ETLRunID`: ingestion run.
- `SourceSheet`: workbook sheet name.
- `SourceRowNumber`: row number in the workbook.
- `InvoiceRaw`, `StockCodeRaw`, `DescriptionRaw`: source text values.
- `QuantityRaw`, `PriceRaw`: source values retained as text.
- `InvoiceDateRaw`: source date retained as text.
- `CustomerIDRaw`, `CountryRaw`: source text values.
- `IngestedAtUtc`: staging ingestion timestamp.

Production schema: `staging`; TEST schema: `staging_test`.

## ETL metadata

- `ETLExecutionLog`: ETL run lifecycle, source/load/reject counters, status and error.
- `ETLSourceFiles`: source file registration, SHA-256 hash and file status.
- `ETLDataQualityResults`: one aggregated result per rule and run.
- `ETLDuplicateRecords`: exact duplicate excess records and retained record.
- `ETLBusinessExceptions`: detailed business exception records.
- `ETLRejectRecords`: rejected/quarantine records and lifecycle status.
- `ETLRejectCorrections`: TEST-only corrected values and approval/application lifecycle.

## Data warehouse

### Dimensions

- `DimDate`: date attributes, surrogate `DateKey`.
- `DimCustomer`: customer ID and UNKNOWN customer key `0`.
- `DimCountry`: country natural name and surrogate key.
- `DimProductService`: stock code, description, product type and activity flags.

### Fact

`FactRetailTransactions` contains one transaction line per unique `RawRecordID`.

- `FactTransactionKey`: surrogate Fact key.
- `DateKey`, `ProductKey`, `CustomerKey`, `CountryKey`: dimension keys.
- `RawRecordID`: staging lineage and idempotency key.
- `ETLRunID`: loading run lineage.
- `InvoiceNumber`, `InvoiceDate`, `Quantity`, `UnitPrice`: parsed values.
- `LineAmount`: persisted quantity multiplied by unit price.
- `TransactionType`: normalized transaction classification.

## Data mart views

- `vw_DailySalesSummary`
- `vw_ProductSalesSummary`
- `vw_CountrySalesSummary`
- `vw_DataQualityMonitoring`
- `vw_ETLRunMonitoring`
- `vw_DataQualitySummary`

Live column definitions and test mart objects are UNVERIFIED.

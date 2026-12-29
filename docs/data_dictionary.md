# Data Dictionary and Warehouse Relationships

## Staging

### `RawRetailTransactions`

One row represents a raw source worksheet row. Source values remain in raw
columns; parsed business values are created later by the Fact candidate logic.

- `RawRecordID`: identity primary key for one staged row.
- `SourceFileID`: source file registration key.
- `ETLRunID`: ingestion run lineage.
- `SourceSheet`, `SourceRowNumber`: workbook lineage.
- `InvoiceRaw`, `StockCodeRaw`, `DescriptionRaw`, `QuantityRaw`,
  `InvoiceDateRaw`, `PriceRaw`, `CustomerIDRaw`, `CountryRaw`: original values
  stored as text.
- `IngestedAtUtc`: staging timestamp.

Production schema: `staging`; TEST schema: `staging_test`.

## ETL metadata

- `ETLExecutionLog`: one run row with lifecycle status, counts, timing and error
  summary. `ETLRunID` is the primary key.
- `ETLSourceFiles`: file identity, SHA-256 hash, path/name, status and owning
  run. `SourceFileID` is the primary key and `FileHash` is unique.
- `ETLDataQualityResults`: aggregate rule result by run and rule. The setup
  scripts define uniqueness on `(ETLRunID, RuleCode)`.
- `ETLDuplicateRecords`: duplicate excess raw IDs and the retained raw ID.
- `ETLBusinessExceptions`: detail rows for business-rule exceptions.
- `ETLRejectRecords`: Fact-load quarantine and lifecycle status, linked to a
  raw record and run; reprocessing can also reference its reprocessing run.
- `ETLRejectCorrections`: TEST-only correction values and approval/application
  lifecycle, linked to a reject and raw record.

## Dimensional warehouse

### Dimensions

- `DimDate`: date surrogate key `DateKey`; unique natural key `FullDate`.
- `DimCustomer`: identity surrogate `CustomerKey`; unique natural key
  `CustomerID`; UNKNOWN customer is represented by key `0`.
- `DimCountry`: identity surrogate `CountryKey`; unique natural key
  `CountryName`.
- `DimProductService`: identity surrogate `ProductKey`; unique natural key
  `StockCode`, with description, product type and activity/classification
  flags.

### Fact: `FactRetailTransactions`

The declared grain is one successfully inserted Fact row for a staging
`RawRecordID`. `FactTransactionKey` is the surrogate primary key;
`RawRecordID` has a unique constraint for idempotency. It is not a declared
foreign key to staging in the checked-in setup scripts. `InvoiceNumber` is a
business attribute and is not unique.

The row stores `DateKey`, `ProductKey`, `CustomerKey`, `CountryKey`,
`RawRecordID`, `ETLRunID`, invoice/date/quantity/price, persisted computed
`LineAmount = Quantity * UnitPrice`, and `TransactionType`.

The SQL setup scripts declare Fact foreign keys to all four dimensions and to
`ETLExecutionLog`. Fact candidate code requires date, product and country
matches. A missing/blank Customer ID maps to the UNKNOWN key `0` when the
candidate is otherwise valid.

### Relationship map

```mermaid
erDiagram
    ETLExecutionLog ||--o{ ETLSourceFiles : owns
    ETLExecutionLog ||--o{ RawRetailTransactions : ingests
    ETLSourceFiles ||--o{ RawRetailTransactions : identifies
    ETLExecutionLog ||--o{ ETLDataQualityResults : records
    ETLExecutionLog ||--o{ ETLDuplicateRecords : records
    ETLExecutionLog ||--o{ ETLBusinessExceptions : records
    ETLExecutionLog ||--o{ ETLRejectRecords : records
    RawRetailTransactions ||--o{ ETLRejectRecords : quarantined_as
    ETLRejectRecords ||--o{ ETLRejectCorrections : corrected_by
    RawRetailTransactions ||--o{ ETLRejectCorrections : corrected_for
    RawRetailTransactions ||--o{ ETLDuplicateRecords : duplicate_or_retained
    ETLExecutionLog ||--o{ FactRetailTransactions : loaded_by
    DimDate ||--o{ FactRetailTransactions : dates
    DimProductService ||--o{ FactRetailTransactions : products
    DimCustomer ||--o{ FactRetailTransactions : customers
    DimCountry ||--o{ FactRetailTransactions : countries
```

The diagram reflects relationships declared in `sql/production_setup.sql` and
`sql/test_setup.sql`; live deployed constraints and trust/enabled state are
UNVERIFIED. `FactRetailTransactions.RawRecordID` is intentionally described as
a unique lineage key, not a declared FK.

## Data Mart views

The setup scripts define the following views under both `mart` and `mart_test`:

- `vw_DailySalesSummary`
- `vw_ProductSalesSummary`
- `vw_CountrySalesSummary`
- `vw_ETLRunMonitoring`
- `vw_DataQualityMonitoring`
- `vw_DataQualitySummary`

`GrossSalesAmount` in the three sales views sums `LineAmount` only for
`NORMAL_TRANSACTION`; it is not net sales. Their line counts include all Fact
transaction types. `vw_DataQualitySummary` aggregates rule-level violations,
which may count one raw row under multiple rules, and averages rule pass rates
without weighting by rule population.

The view definitions are present in repository SQL. Their deployed definitions,
permissions and returned data are UNVERIFIED. A read-only Streamlit dashboard
under `dashboard/app.py` queries these views; it does not create a customer
analysis because no customer-sales view is defined. No notebook or Power BI
artifact is currently checked in.

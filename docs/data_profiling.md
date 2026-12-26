# Data Profiling Report

## 1. Dataset Information

- Dataset: Online Retail II
- Source: UCI Machine Learning Repository
- Format: Excel
- Sheets: Year 2009-2010, Year 2010-2011
- Total columns: 8

## 2. Data Quality Findings

### Missing Values
See reports/missing_values.csv

### Duplicate Records
See reports/quality_summary.csv

### Business Anomalies
- Negative quantity
- Zero price
- Negative price
- Cancellation invoices
- Missing customer identifiers

## 3. Initial Observations

The dataset contains missing values,
duplicate records and business exceptions.

These findings will be used to define
the data quality validation rules.

## 4. Next Steps

Historical next steps from the initial profiling phase:

- Define data quality rules.
- Design SQL Server staging tables.
- Implement the ETL pipeline.

Current implementation status:

- DQ and duplicate modules have been implemented.
- SQL staging, ETL, warehouse, and mart objects are defined in `sql/DATA_ETL.sql` and `sql/Full_SQL.sql`.
- The orchestrator, fact loader, and reprocessing workflow are TEST-oriented.
- Live database counts and deployed objects remain UNVERIFIED until read-only metadata inspection is performed.
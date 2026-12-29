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

## 3. Interpretation and provenance boundary

The CSV files under `reports/` are aggregate profiling artifacts for the
source dataset. The values shown there are not ETL-run outputs, warehouse
counts, current integration-test results, or a live database dashboard. They
were not regenerated or independently validated during this documentation
review.

The profiling findings informed the current DQ catalog. Implemented code now
exists for critical checks, warning summaries, business exceptions, duplicate
detection, incremental dimensions/Fact loading, quarantine and a TEST-only
correction/reprocessing workflow. See
[`data_quality_rule_catalog.md`](data_quality_rule_catalog.md),
[`etl_pipeline.md`](etl_pipeline.md), and
[`data_dictionary.md`](data_dictionary.md) for current design details.

The SQL objects are defined in the checked-in `sql/test_setup.sql` and
`sql/production_setup.sql` files. The historical references to `sql/DATA_ETL.sql`
and `sql/Full_SQL.sql` are removed because those are not the current setup
entry points in this repository. The orchestrator, ingestion, validation,
duplicate/business-exception, dimension and Fact paths resolve TEST/PRODUCTION
schemas from configuration; rejected-record corrections and reprocessing are
TEST-only. This is static code/setup evidence, not live deployment proof.

## 4. Reporting status

The repository includes a read-only Streamlit dashboard that queries the six
SQL mart views in `mart` and `mart_test`. It is a presentation client, not a
source of data or an ETL runner. The views are defined in setup scripts, but
deployed view definitions, database permissions, dashboard connectivity, and
current result sets remain **UNVERIFIED**. Do not present the checked-in
profiling CSV values as current ETL or Data Warehouse performance metrics.

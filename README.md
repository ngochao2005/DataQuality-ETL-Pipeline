# Data Quality ETL Pipeline

End-to-End Data Engineering Pipeline for Data Quality Management.

This project ingests Online Retail II XLSX data, preserves raw source values in a staging layer, applies data-quality and business rules, incrementally loads dimensions and facts in Microsoft SQL Server, quarantines rejected records, and exposes sales and monitoring SQL views.

## Technology

- Python
- Pandas
- OpenPyXL
- SQLAlchemy
- pyodbc
- Microsoft SQL Server
- T-SQL
- pytest
- Git and GitHub

## Business problem

Retail transaction data can contain missing fields, invalid values, duplicates, cancellations, negative quantities, zero or negative prices, and invalid dimension mappings. The pipeline separates critical errors, warnings, business exceptions, duplicates, and fact-load rejects while retaining source lineage.

## Architecture

```mermaid
flowchart LR
    A[XLSX source files] --> B[Discover files and calculate SHA-256]
    B --> C[ETLSourceFiles]
    B --> D[RawRetailTransactions staging]
    D --> E[Critical DQ DQ001-DQ004]
    D --> F[Warning DQ DQ005-DQ007]
    D --> G[Duplicate detection DQ012]
    D --> H[Business exceptions DQ008-DQ011]
    D --> I[Incremental dimensions]
    I --> J[Incremental Fact loading]
    J --> K[FactRetailTransactions]
    J --> L[ETLRejectRecords]
    L --> M[TEST correction and reprocessing]
    M --> K
    K --> N[mart SQL views]
```

Production-oriented schemas are `staging`, `etl`, `dw`, and `mart`. TEST schemas are `staging_test`, `etl_test`, `dw_test`, and `mart_test`.

## ETL workflow

The orchestrator in `src/orchestrator.py` implements the following TEST-only sequence:

1. Create an ETL run.
2. Discover XLSX files and ingest raw rows.
3. Run critical data-quality validation.
4. Run warning validation.
5. Detect exact duplicates.
6. Detect business exceptions.
7. Incrementally load dimensions.
8. Incrementally load valid Fact rows and quarantine rejects.
9. Finalize the ETL run.

## Data quality

- DQ001-DQ004: missing or invalid invoice, stock code, date, and quantity.
- DQ005-DQ007: missing country, customer ID, and description warnings.
- DQ008-DQ011: cancellations, negative quantity, zero price, and negative price exceptions.
- DQ012: exact duplicate excess records.

The detailed catalog is in [docs/data_quality_rule_catalog.md](docs/data_quality_rule_catalog.md).

## Duplicate detection

Exact duplicate detection partitions staged records on the eight original source columns and retains the lowest `RawRecordID`. Source files are also tracked by SHA-256 hash, and Fact loading protects `RawRecordID` through a unique constraint.

## Business exception handling

Business exceptions are recorded separately from critical rejection. Cancelled transactions, negative quantities outside cancellations, zero prices, and negative prices are retained as exceptions according to the current implementation.

## Staging and warehouse

### Staging

`RawRetailTransactions` stores raw source values and source lineage:

- `RawRecordID`
- `SourceFileID`
- `ETLRunID`
- `SourceSheet`
- `SourceRowNumber`
- Original raw fields

### Dimensions

- `DimDate`
- `DimCustomer`
- `DimCountry`
- `DimProductService`

The customer dimension includes an UNKNOWN member with `CustomerKey = 0`.

### Fact

`FactRetailTransactions` stores one transaction line per unique staging `RawRecordID`, with dimension keys, invoice details, quantity, unit price, persisted line amount, and transaction type.

## Incremental loading

Fact candidates are scoped to the current ETL run, classified in T-SQL temp tables, quarantined when invalid, and inserted when valid. Existing Fact and Reject rows are excluded to preserve idempotency.

## Error handling and logging

The application uses SQLAlchemy transactions, staged file and ETL run records, logging, bounded error messages, and TEST reprocessing lifecycle updates. The orchestrator centralizes final ETL run status.

## Testing

Unit tests cover configuration, ingestion helpers, and orchestrator behavior.

Integration tests cover database connection, incremental Fact loading, idempotency, and reprocessing outcomes. Integration tests are skipped unless explicitly enabled and must verify `PIPELINE_ENV=TEST`.

```powershell
pytest tests/unit -q
```

```powershell
$env:PIPELINE_ENV = "TEST"
$env:RUN_INTEGRATION_TESTS = "1"
pytest tests/integration -q
Remove-Item Env:RUN_INTEGRATION_TESTS
Remove-Item Env:PIPELINE_ENV
```

Do not enable integration tests against production schemas.

## SQL Server setup

This project expects database `DataQualityDB`.

Use the clean setup scripts instead of executing the local database dump:

- [sql/test_setup.sql](sql/test_setup.sql)
- [sql/production_setup.sql](sql/production_setup.sql)
- [sql/README.md](sql/README.md)

Environment configuration is provided through `.env`:

```text
DB_SERVER=
DB_NAME=DataQualityDB
DB_DRIVER=ODBC Driver 18 for SQL Server
DB_TRUSTED_CONNECTION=yes
DB_TRUST_SERVER_CERTIFICATE=yes
```

See [docs/database_setup.md](docs/database_setup.md).

Database setup scripts must be reviewed before execution. Do not run `Full_SQL.sql` blindly. The full dump is excluded from version control because it may contain machine-specific SQL Server file paths.

`PIPELINE_ENV` is required and has no production default:

- `PIPELINE_ENV=TEST` for TEST schemas.
- `PIPELINE_ENV=PRODUCTION` plus `ALLOW_PRODUCTION=YES` for an explicitly authorized production run.

```powershell
$env:PIPELINE_ENV = "TEST"
```

## Installation

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` locally. Never commit `.env`.

## Running

The TEST orchestrator can be invoked only after confirming TEST database configuration:

```powershell
$env:PIPELINE_ENV = "TEST"
.\.venv\Scripts\python.exe -m src.orchestrator
Remove-Item Env:PIPELINE_ENV
```

Do not run the original Excel dataset or pipeline automatically against production.

## Project structure

```text
src/        Python pipeline implementation
sql/        SQL Server object scripts
tests/      Unit and integration tests
docs/       Architecture and operational documentation
scripts/    TEST workbook helper scripts
reports/    Aggregate profiling reports
.github/    Copilot instructions and reusable prompts
```

## Current limitations

- The orchestrator, Fact loader, and reprocessing module are TEST-oriented.
- Production execution support is not yet complete.
- Integration tests require external TEST database state.
- No scheduler or deployment workflow is included.
- Power BI and Docker/Airflow are planned improvements, not implemented features.

## Future improvements

- Reproducible TEST database setup and cleanup.
- Production execution support with least-privilege credentials.
- Retry and concurrent-run protection.
- Step-level ETL timing and structured observability.
- Power BI semantic model and dashboard.

# Data Quality ETL Pipeline

A Python and T-SQL data engineering project for ingesting Online Retail II workbooks, validating source records, loading a dimensional warehouse, and publishing SQL reporting views in Microsoft SQL Server.

## Technology

- Python
- Pandas
- OpenPyXL
- SQLAlchemy
- pyodbc
- Microsoft SQL Server
- T-SQL
- pytest
- Streamlit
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

The orchestrator in `src/orchestrator.py` runs the same sequence against the environment selected by `PIPELINE_ENV`:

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

`FactRetailTransactions` stores at most one inserted Fact row for each staging `RawRecordID`. Its declared grain is one accepted staged source row, identified by `RawRecordID`; `InvoiceNumber` is not the grain key. `FactTransactionKey` is the surrogate primary key and `RawRecordID` has a unique constraint. The setup scripts define foreign keys from Fact to Date, Product, Customer, Country, and ETL run. They do not declare a Fact-to-staging FK on `RawRecordID`; that value is the lineage/idempotency key.

The design is a small star schema: the Fact references `DimDate`, `DimProductService`, `DimCustomer`, and `DimCountry`. Customer ID can be missing; valid Fact candidates map it to the UNKNOWN customer member with key `0`. Date, product, and country mappings are required for Fact insertion.

## Incremental loading

Dimension members are inserted when their natural key is not already present. Integration workflows can scope TEST dimension source reads to their own `ETLRunID`; the default library/orchestrator call retains whole-view behavior. Fact candidates are scoped to the current ETL run, classified in T-SQL temporary tables, quarantined when invalid, and inserted when valid. Existing Fact and Reject rows are excluded; the unique `RawRecordID` constraint is an additional idempotency boundary.

Duplicate detection writes only excess exact-duplicate `RawRecordID` values to `ETLDuplicateRecords`, along with the source `ETLRunID` and the retained representative ID. For a non-empty run, Fact loading requires the run's DQ012 result and a valid matching duplicate inventory, then excludes excess IDs from that same source run. The lowest-`RawRecordID` representative remains eligible. Missing or inconsistent DQ012 evidence fails closed before Fact classification; an empty run retains its successful no-op behavior. Reprocessing also checks duplicate evidence against the original source run and refuses a duplicate excess ID. These behaviors are covered by unit tests and TEST-schema integration tests on SQL Server `DataQualityDB`.

## Data Mart and demo outputs

The setup scripts define six views in each mart schema (`mart` and `mart_test`):

- `vw_DailySalesSummary`: daily line count, normal-transaction quantity, and normal-transaction `LineAmount` sum.
- `vw_ProductSalesSummary`: the same normal-transaction quantity/amount measures by product, plus product type/special-item attributes.
- `vw_CountrySalesSummary`: the same measures by country.
- `vw_ETLRunMonitoring`: run status, duration, and source/load/reject counters.
- `vw_DataQualityMonitoring`: rule results with a derived monitoring status.
- `vw_DataQualitySummary`: per-run rule count, summed violations, severity totals, and average rule pass rate.

The sales-view field named `GrossSalesAmount` sums only rows classified `NORMAL_TRANSACTION`; it is not a net-sales measure and excludes cancellation, zero-price, negative-quantity exception, and bad-debt transaction types. `TotalTransactions`/`TotalTransactionLines` count Fact rows across types. `vw_DataQualitySummary.TotalRuleViolations` sums rule-level counts, so the same raw row can contribute to multiple rules; `AveragePassRate` is an unweighted average of rule pass rates. Interpret these measures with those definitions.

The repository includes a read-only Streamlit dashboard at `dashboard/app.py`. It queries only the six existing views in `mart` or `mart_test`; it does not run ETL or write warehouse data. Existing `reports/*.csv` files remain aggregate profiling artifacts, not verified live warehouse or current ETL-run results. The dashboard presents daily normal sales, product/country rankings, ETL run status, and rule-level DQ results. A customer-level sales view is not currently defined.

The dashboard has not yet been launched against a live SQL Server session. Use the command below after confirming the configured environment targets `mart_test` under the provisioned non-`dbo` principal:

```powershell
$env:PIPELINE_ENV = "TEST"
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py
```

The application shows the selected TEST or PRODUCTION mart schema. It displays a connection/read-access message when configuration or view access is unavailable and does not show connection details. Production still requires the existing explicit `ALLOW_PRODUCTION=YES` opt-in and is not a demo target. Live dashboard launch remains unverified.

## Error handling and logging

The application uses SQLAlchemy transactions, staged file and ETL run records, logging, bounded error messages, and TEST reprocessing lifecycle updates. The orchestrator centralizes final ETL run status.

## Testing

Unit tests pin `PIPELINE_ENV=TEST` and `ALLOW_PRODUCTION=NO`, and cover
configuration, ingestion helpers, incremental Fact candidate selection,
rejected-record correction/reprocessing rules, run lifecycle guards, and
orchestrator behavior. They do not prove live SQL Server
compatibility or production permissions. Integration tests cover database
connection, incremental Fact loading, idempotency, and TEST reprocessing.
Integration tests are skipped unless explicitly enabled and must verify
`PIPELINE_ENV=TEST`, `DataQualityDB`, and a non-`dbo` database user.
The latest verified TEST runtime results are:

- **Unit tests:** `411 passed in 5.97s`.
- **Integration tests:** `16 passed in 2.92s` on SQL Server `DataQualityDB`
  (TEST schemas: `staging_test`, `etl_test`, `dw_test`, `mart_test`) using
  the dedicated non-`dbo`, non-`sysadmin` SQL login `etl_test_runner`.
- **Provisioning:** `sql/security/provision_test_runner.sql` succeeded with
  **46 object-level TEST grants**. The **232-name** `sys` list in the
  provisioning and diagnostic scripts is an explicit read-only metadata
  allowlist used by the `THROW 51018` security check, not 232 granted
  permissions.
- **Production isolation (sampled):** 5 representative Production objects were
  checked and showed no effective `SELECT`, `INSERT`, `UPDATE`, or `DELETE`
  access for `etl_test_runner`. This is a sample check, not an audit of every
  Production object.

```powershell
.\.venv\Scripts\pytest.exe tests/unit -q
```

Do not enable integration tests against Production schemas or an unconfirmed
server. Fixtures write and clean synthetic rows in `_test` objects; SQL
`DELETE` permissions are table-wide even though fixture predicates use
registered IDs. Test-created dimension members persist in `dw_test`.

Running integration tests requires:

- `PIPELINE_ENV=TEST`
- `ALLOW_PRODUCTION=NO`
- `RUN_INTEGRATION_TESTS=1`
- Local secure configuration for the dedicated `etl_test_runner` SQL login
  (never commit or paste passwords in commands or documentation).

The command shape is:

```powershell
$env:PIPELINE_ENV = "TEST"
$env:ALLOW_PRODUCTION = "NO"
$env:RUN_INTEGRATION_TESTS = "1"
pytest tests/integration -q
Remove-Item Env:RUN_INTEGRATION_TESTS
Remove-Item Env:ALLOW_PRODUCTION
Remove-Item Env:PIPELINE_ENV
```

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

Windows Integrated Authentication is the default. TEST-only SQL Authentication
is also implemented; credentials must come from an approved local secret
mechanism. See [docs/testing_guide.md](docs/testing_guide.md) for the auth
contract. Do not put credentials in README commands, reports, or screenshots.

## Running

No source workbook is committed under `data/test` (that directory is ignored).
Prepare or supply a workbook matching the required columns before running the
orchestrator. Run it against the verified isolated TEST target using the
dedicated TEST-only principal `etl_test_runner`. Credentials must be supplied
through an approved local secret mechanism; never include passwords in commands
or documentation. The command shape is:

```powershell
$env:PIPELINE_ENV = "TEST"
$env:TEST_SOURCE_FILES = "<existing-workbook.xlsx>"
.\.venv\Scripts\python.exe -m src.orchestrator
Remove-Item Env:TEST_SOURCE_FILES
Remove-Item Env:PIPELINE_ENV
```

TEST ingestion reads only from `data/test`. `TEST_SOURCE_FILES` is an optional,
comma-separated list of workbook filenames in that directory. When omitted, all
supported `.xlsx` files in `data/test` may be discovered. PRODUCTION ingestion
requires `PRODUCTION_SOURCE_FILES`, a comma-separated explicit list of workbook
filenames directly under `data/raw`; automatic Production discovery is disabled.
Each selected file must exist and have the `.xlsx` extension. Multiple files are
supported, and existing SHA-256 file-hash registration preserves per-file
idempotency.

The shared orchestrator, ingestion, validation, duplicate detection, business
exception, dimension, and Fact modules now resolve their schemas through
`src.config`. PRODUCTION requires both `PIPELINE_ENV=PRODUCTION` and
`ALLOW_PRODUCTION=YES`; configuration without that opt-in fails closed.
PRODUCTION is code-path supported, but this repository has no current live
Production runtime verification. Do not run it until the database identity,
live schema, permissions, source-file selection, and operational approval have
been verified independently.

Correction and rejected-record reprocessing remain TEST-only. The legacy
`src/ingest_test_data.py` is also TEST-only and is not used by the shared
orchestrator.

## Project structure

```text
src/        Python pipeline implementation
dashboard/  Read-only Streamlit client for existing SQL Data Mart views
sql/        SQL Server object scripts
tests/      Unit and integration tests
docs/       Architecture and operational documentation
scripts/    TEST workbook helper scripts
reports/    Aggregate profiling reports
.github/    Copilot instructions and reusable prompts
```

## Current limitations

- TEST runtime is verified (`411` unit tests passed, `16` integration tests
  passed on SQL Server `DataQualityDB` TEST schemas under `etl_test_runner`
  with 46 object-level TEST grants).
- Production ETL runtime has not been verified; compatibility is established
  only by static code and setup script review.
- Effective Production permission absence was verified on 5 representative
  objects only, not across all Production objects.
- Dashboard live launch against `mart_test` has not yet been verified.
- The orchestrator, ingestion, validation, duplicate detection, business
  exception, dimension, and Fact modules support both configured schema sets.
- Correction and reprocessing modules remain TEST-only by design.
- Integration tests require external TEST database state.
- No scheduler or deployment workflow is included.
- No notebook or Power BI artifact is included. The Streamlit dashboard reads
  SQL mart views; aggregate profiling CSVs are not live dashboard results.

## Future improvements

- Reproducible TEST database setup and cleanup.
- Least-privilege Production account review and authorized runtime validation.
- Retry and concurrent-run protection.
- Step-level ETL timing and structured observability.
- Power BI semantic model if a later reporting workflow needs it.

# Technical Review Before Merge

Repository: `ngochao2005/DataQuality-ETL-Pipeline`

Branch reviewed: `portfolio/sql-ci-professionalization`

Pull Request: #1

Review date: 2026-12-26

Scope: static source, SQL, documentation, test, and CI review only.

## 1. Executive summary

The pull request adds useful clean setup scripts and unit-only CI, but it is not safe to merge as a complete database reproduction change.

The setup scripts are SQL Server DDL and are written with no destructive statements. However, the scripts do not reproduce all objects present in the existing database dump, omit important indexes, and do not guarantee that existing-but-different objects are compatible. Their "creates missing objects only" behavior may also hide schema drift.

The more serious repository risk is environment selection. [src/config.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/config.py) defaults `PIPELINE_ENV` to `PRODUCTION`. This can route standalone modules and scripts to production schemas even when no environment was intentionally selected.

**Merge recommendation: REQUEST CHANGES**

## 2. SQL object consistency matrix

### 2.1 Python module to SQL object mapping

| Python module | SQL object | Operation | Required columns |
|---|---|---|---|
| [src/ingest_to_staging.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/ingest_to_staging.py) | `staging*.RawRetailTransactions` | INSERT | `RawRecordID`, `SourceFileID`, `ETLRunID`, `SourceSheet`, `SourceRowNumber`, `InvoiceRaw`, `StockCodeRaw`, `DescriptionRaw`, `QuantityRaw`, `InvoiceDateRaw`, `PriceRaw`, `CustomerIDRaw`, `CountryRaw`, `IngestedAtUtc` |
| [src/ingest_to_staging.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/ingest_to_staging.py) | `etl*.ETLSourceFiles` | SELECT, INSERT, UPDATE | `SourceFileID`, `ETLRunID`, `FileName`, `FilePath`, `FileHash`, `FileFormat`, `FileSizeBytes`, `SourceSheetCount`, `FileStatus`, `CreatedAt`, `IsTestFile` |
| [src/validate_data_quality.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/validate_data_quality.py) | `staging*.RawRetailTransactions` | SELECT/CROSS APPLY | `RawRecordID`, `ETLRunID`, `InvoiceRaw`, `StockCodeRaw`, `InvoiceDateRaw`, `QuantityRaw` |
| [src/validate_data_quality.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/validate_data_quality.py) | `etl*.ETLExecutionLog` | SELECT validation | `ETLRunID`, `RunStatus` |
| [src/validate_data_quality.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/validate_data_quality.py) | `etl*.ETLDataQualityResults` | INSERT/duplicate check | `DataQualityResultID`, `ETLRunID`, `RuleCode`, `RuleName`, `RuleCategory`, `Severity`, `TotalRecords`, `PassedRecords`, `FailedRecords`, `PassRate`, `FailRate`, `ExecutedAt` |
| [src/validate_data_quality.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/validate_data_quality.py) | `etl*.ETLRejectRecords` | INSERT | `RejectRecordID`, `ETLRunID`, `RawRecordID`, `PrimaryRuleCode`, `RejectionReason`, `ViolationDetails`, `RejectedAt` |
| [src/validate_data_quality_warnings.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/validate_data_quality_warnings.py) | `staging*.RawRetailTransactions` | SELECT counts | `ETLRunID`, `CountryRaw`, `CustomerIDRaw`, `DescriptionRaw` |
| [src/validate_data_quality_warnings.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/validate_data_quality_warnings.py) | `etl*.ETLDataQualityResults` | INSERT/duplicate check | All fields listed for DQ results |
| [src/detect_duplicates.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/detect_duplicates.py) | `staging*.RawRetailTransactions` | window duplicate query | Eight original raw columns, `RawRecordID`, `ETLRunID` |
| [src/detect_duplicates.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/detect_duplicates.py) | `etl*.ETLDuplicateRecords` | INSERT/SELECT | `DuplicateRecordID`, `ETLRunID`, `RawRecordID`, `KeptRawRecordID`, `GroupRecordCount`, `DetectedAt` |
| [src/detect_business_exceptions.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/detect_business_exceptions.py) | `staging*.RawRetailTransactions` | SELECT/INSERT | `RawRecordID`, `ETLRunID`, `InvoiceRaw`, `QuantityRaw`, `PriceRaw` |
| [src/detect_business_exceptions.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/detect_business_exceptions.py) | `etl*.ETLBusinessExceptions` | INSERT | `BusinessExceptionID`, `ETLRunID`, `RawRecordID`, `RuleCode`, `ExceptionType`, `ExceptionDescription`, `DetectedAt` |
| [src/load_dimensions_incremental.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/load_dimensions_incremental.py) | staging view | SELECT | `InvoiceDateRaw`, `CountryRaw`, `CustomerIDRaw`, `StockCodeRaw`, `DescriptionRaw`, `RawRecordID`, all original raw columns |
| [src/load_dimensions_incremental.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/load_dimensions_incremental.py) | `dw*.DimDate`, `DimCustomer`, `DimCountry`, `DimProductService` | INSERT/SELECT | Date, customer, country, stock code, description, product classification and active columns |
| [src/load_fact_incremental.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/load_fact_incremental.py) | staging view | candidate SELECT | All eight raw source columns, `RawRecordID`, `ETLRunID` |
| [src/load_fact_incremental.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/load_fact_incremental.py) | `dw*.FactRetailTransactions` | INSERT/SELECT | `DateKey`, `ProductKey`, `CustomerKey`, `CountryKey`, `RawRecordID`, `ETLRunID`, `InvoiceNumber`, `InvoiceDate`, `Quantity`, `UnitPrice`, `LineAmount`, `TransactionType`, `LoadedAtUtc` |
| [src/load_fact_incremental.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/load_fact_incremental.py) | `dw*.DimDate`, `DimProductService`, `DimCustomer`, `DimCountry` | JOIN/mapping | Matching surrogate keys and natural keys |
| [src/load_fact_incremental.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/load_fact_incremental.py) | `etl*.ETLRejectRecords` | INSERT/SELECT | Reject and pre-load validation columns |
| [src/reprocess_rejected_records.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/reprocess_rejected_records.py) | `etl_test.ETLRejectRecords` | SELECT/UPDATE | Lifecycle and reprocessing-run columns |
| [src/reprocess_rejected_records.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/reprocess_rejected_records.py) | `etl_test.ETLRejectCorrections` | SELECT/UPDATE | Correction ID, reject/raw IDs, eight corrected raw fields, status and applied timestamp |
| [src/reprocess_rejected_records.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/reprocess_rejected_records.py) | `staging_test.RawRetailTransactions` | SELECT corrected overlay | All original raw staging columns |
| [src/reprocess_rejected_records.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/reprocess_rejected_records.py) | `dw_test.FactRetailTransactions` | INSERT/SELECT | Same required fact columns as incremental Fact loader |
| [src/orchestrator.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/orchestrator.py) | `etl*.ETLExecutionLog` | INSERT/UPDATE | `ETLRunID`, `PipelineName`, `StartTime`, `EndTime`, `RunStatus`, source/load/reject counts, `ErrorMessage` |

### 2.2 Data types

The setup scripts use SQL Server types compatible with SQLAlchemy and the Python code:

- `bigint` maps to Python integers.
- `uniqueidentifier` is passed as normalized UUID text and should map successfully through pyodbc/SQLAlchemy.
- `datetime2` is compatible with Python datetime values, although the application mainly compares raw strings and uses SQL conversion.
- `decimal(18,4)` is compatible with SQLAlchemy Decimal and pytest approximate float conversion.
- `nvarchar` is compatible with returned Python strings.
- `identity` and generated Fact keys do not need explicit Python values.

Potential issue: [src/ingest_test_data.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/ingest_test_data.py) references `SourceFileName`, while the current [src/ingest_to_staging.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/ingest_to_staging.py) references `SourceFileID` and `ETLSourceFiles`. The TEST setup includes both columns, so it is more compatible than the initial staging shape, but this legacy module should not be treated as the active ingestion path.

### 2.3 Critical SQL issues

1. **Production setup omits existing mart views**

   The actual full dump includes sales, DQ, and monitoring views. The production setup creates only `vw_ETLRunMonitoring`, `vw_DataQualityMonitoring`, and `vw_DailySalesSummary`. Missing:

   - `mart.vw_ProductSalesSummary`
   - `mart.vw_CountrySalesSummary`
   - `mart.vw_DataQualitySummary`

   This is an incomplete reproduction for the documented Data Mart.

2. **TEST setup omits existing mart views**

   The TEST setup creates only `vw_ETLRunMonitoring` and `vw_DataQualityMonitoring`. Missing test equivalents of:

   - `vw_DailySalesSummary`
   - `vw_ProductSalesSummary`
   - `vw_CountrySalesSummary`
   - `vw_DataQualitySummary`

   The [Full_SQL.sql](/d:/WorkSpace/DataQuality-ETL-Pipeline/sql/Full_SQL.sql) dump contains these objects. They are omitted from the clean scripts.

3. **Setup scripts omit indexes**

   The full dump includes indexes for:

   - Fact dimension keys and invoice number.
   - ETL run IDs.
   - Reject raw record ID.
   - Staging run/source IDs.
   - TEST correction raw record ID.

   The setup scripts only have primary keys and unique constraints. This can cause larger staging and Fact queries to degrade substantially.

4. **Setup scripts do not enforce rerun-safe object compatibility**

   Each script checks only `OBJECT_ID`. If an object exists with missing columns or wrong types, the script skips it and may return success. It also adds constraints after creation but does not verify existing constraint status or existing object shape.

5. **Foreign key coverage is incomplete in TEST staging**

   The TEST setup does not add an ETL run foreign key for `dw_test.FactRetailTransactions` in the actual full dump, but the clean script adds one. This may be stricter than the live deployed object and could break synthetic fixture inserts if no matching ETL run exists.

   Conversely, this strictness is appropriate for application integrity if test fixtures provide matching runs.

6. **Production setup omits the production Reject lifecycle columns**

   The production setup currently matches the old production reject table shape and has no `RejectStatus`, but production reprocessing is currently TEST-only. If production reprocessing is enabled later, the production reject table would require the TEST lifecycle columns or a deliberate production lifecycle design.

7. **Staging table nullability differs**

   The production setup requires `SourceSheet` and `SourceRowNumber`. The existing full dump appears to require `SourceSheet` and source row; TEST setup makes both nullable. This may allow invalid TEST staging data not permitted in production. The TEST setup should preserve the actual application contract or intentionally assert stricter validation.

8. **UNKNOWN customer member insertion is not identity safe under every rerun**

   Key `0` is inserted with `IDENTITY_INSERT`. If key `0` exists with `CustomerID='UNKNOWN'` but `IsUnknown=0`, the script throws. If key `0` exists with `IsUnknown=1` and a different CustomerID, it does not validate `CustomerID`. The validation should enforce exactly one UNKNOWN member and a stable key plus stable natural value.

9. **No `UPDLOCK`, row locking or transaction wrapper is part of setup**

   Setup DDL is not itself application logic. The missing production setup issue is that DDL should not be described as migration-safe without transaction/rollback and live-schema drift checks.

### 2.4 Consistency with constraints

Present:

- Raw primary keys.
- DQ unique run/rule.
- Reject unique run/raw.
- Duplicate unique run/raw.
- Business exception unique run/raw/rule.
- Fact unique RawRecordID.
- Dimension natural-key uniqueness.
- Transaction type checks.
- UNKNOWN customer member logic.
- Duplicate count/not-self checks.
- Execution status checks.

Missing or not fully matched:

- Setup-created indexes.
- TEST correction reprocessed run foreign key.
- Lifecycle constraints in production reject table.
- Some test and production mart objects.
- Existing object drift validation.
- Any explicit index on `ETLRejectRecords.Reprocess...` if required by application.

### 2.5 Creation order

Creation order is mostly correct:

1. Schemas.
2. Staging and ETL metadata.
3. Dimension and Fact tables.
4. UNKNOWN customer.
5. Views.
6. Foreign keys.

The TEST staging view is created after `ETLSourceFiles`, which satisfies its dependency.

Potential issue: the staging view inner join requires `SourceFileID`, but the setup permits `SourceFileID=NULL` in TEST staging. Such rows do not appear in the view. That is compatible with current ingestion, which always provides SourceFileID, but not with legacy `ingest_test_data.py`, which may insert no SourceFileID.

## 3. Environment safety assessment

[src/config.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/config.py) defaults `PIPELINE_ENV` to `PRODUCTION`.

This is a real risk:

- A missing environment variable routes standalone ingestion and dimension modules to production schemas.
- Database connection selection is separate and can be pointed at `DataQualityDB`, but schema routing is controlled by `PIPELINE_ENV`.
- Invalid values are rejected, which is positive.
- The orchestrator explicitly rejects PRODUCTION.
- The Fact loader and reprocessor explicitly reject non-TEST.
- Standalone [src/ingest_to_staging.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/ingest_to_staging.py) can execute production ingestion if environment is omitted.
- Standalone dimension loading can execute production dimensions if environment is omitted.
- Standalone DQ, duplicate, and business-exception modules can route to production schemas if environment is omitted.

Recommended fail-safe design:

1. Remove the implicit `PRODUCTION` default.
2. If no `PIPELINE_ENV` is provided, require explicit selection or default to TEST.
3. If safe default is desired, default to `TEST`.
4. Keep invalid values rejected.
5. Production execution should require an explicit opt-in such as `PIPELINE_ENV=PRODUCTION` plus a separate production confirmation flag.
6. TEST modules must never construct production table names or staging views.
7. Production modules should verify a production opt-in and database name before engine use.
8. `database.py` should validate required environment variables instead of constructing an ODBC URL with `None`.
9. CI and tests should explicitly set `PIPELINE_ENV=TEST` or run with TEST-only unit isolation.

**Severity: Critical**

## 4. SQL validation plan

No SQL Server connection or SQL execution was performed.

### 4.1 Environment

Use:

- A disposable database or dedicated disposable TEST schemas.
- Never use `DataQualityDB` production data or shared production schemas.
- No original Excel source.
- Synthetic data only.
- Record and cleanup every UUID and RawRecordID range before/after testing.

Preferred approach:

- Create a disposable TEST database if infrastructure allows.
- If schemas must be used inside a shared database, isolate synthetic records with reserved IDs and ETLRunIDs.
- Use one transaction per validation and one explicit rollback/cleanup procedure.

### 4.2 Setup validation

Before DDL:

1. Start with a database backup or disposable instance.
2. Record existing object inventory.
3. Confirm no production application is connected.
4. Confirm `USE [disposable_test_database]`.
5. Run `test_setup.sql`.
6. Query `sys.objects`, `sys.columns`, `sys.foreign_keys`, `sys.indexes`, and `sys.check_constraints`.

Expected:

- Four TEST schemas exist.
- All core TEST tables exist.
- Views resolve without binding errors.
- UNKNOWN customer key `0` exists and `IsUnknown=1`.
- No production object was created or altered.

### 4.3 Synthetic setup

Create one synthetic ETL run and source file:

- ETLRunID: reserved test UUID.
- SourceFileID: synthetic file.
- One valid staging row.
- One invalid quantity row.
- One exact duplicate pair.
- One cancellation row.
- One zero-price row.
- One missing country row.
- One missing customer row.

Do not use real Online Retail IDs or original workbook data.

### 4.4 Constraint checks

Verify:

- Fact `RawRecordID` uniqueness rejects a second insert.
- Reject run/raw uniqueness rejects duplicate quarantine.
- Duplicate run/raw uniqueness rejects duplicate detection reruns.
- DQ run/rule uniqueness rejects duplicate result inserts.
- Business-exception run/raw/rule uniqueness rejects duplicate exceptions.
- Foreign key rejects reject dimensions or ETL runs that do not exist.
- Transaction type check accepts only the implemented values.
- DQ counts satisfy passed + failed = total.
- Duplicate table rejects same RawRecordID as kept record.

### 4.5 Idempotency and rerun checks

1. Run synthetic ingestion once.
2. Record SourceFileID and staging RawRecordIDs.
3. Re-run with the same synthetic file hash.
4. Confirm no duplicate staging rows or no duplicate source registration.
5. Run Fact loader twice.
6. Confirm no duplicate Fact row.
7. Confirm no duplicate Reject row.
8. Run duplicate detection twice.
9. Confirm rerun guard or controlled no-op behavior is present.
10. Run reprocessing once and confirm lifecycle transitions.
11. Re-run reprocessing and confirm no second Fact row.

Expected rerun:

- Fact count remains one for each raw ID.
- Reject count remains one for each raw ID.
- Reprocess run returns success/no-candidate or controlled no-op.
- Reject status becomes `RESOLVED`.
- Correction status becomes `APPLIED`.

### 4.6 Cleanup

Before cleanup:

- Export a test result summary.
- Delete synthetic Fact rows first.
- Delete synthetic reject/correction/duplicate/exception/DQ rows.
- Delete synthetic staging rows.
- Delete synthetic source file records.
- Delete synthetic ETL run records.
- Delete synthetic dimension members only if they were created exclusively for the test.
- Never use `TRUNCATE` or broad deletes on existing user data.
- Prefer database rollback or snapshot for setup validation.
- At final cleanup, verify reserved test UUIDs and synthetic RawRecordIDs are absent.

## 5. CI and test assessment

### 5.1 CI workflow

[.github/workflows/ci.yml](/d:/WorkSpace/DataQuality-ETL-Pipeline/.github/workflows/ci.yml) uses:

- `ubuntu-latest`.
- Python 3.12.
- `requirements.txt`.
- `compileall`.
- `pytest tests/unit -q`.

Strengths:

- Pull requests and pushes to main trigger CI.
- Integration tests are excluded.
- SQL Server credentials are not configured.
- `RUN_INTEGRATION_TESTS=0`.
- `PIPELINE_ENV=TEST`.

Potential accidental connection:

- Unit test collection imports `src.ingest_to_staging`, which imports `src.database` and creates a SQLAlchemy engine.
- It does not execute `engine.connect()` in the unit test path.
- CI sets no database credentials, so a future test that calls database code could attempt to connect but would fail safely because no engine connection is explicitly mocked.
- A CI runner should not contain a local SQL Server `.env`.

The CI is database-independent in its current observed configuration.

### 5.2 Test discovery

Unit test discovery is explicit and safe:

- `tests/unit/test_config.py`
- `tests/unit/test_ingestion_helpers.py`
- `tests/unit/test_orchestrator.py`

Integration tests are not discovered by `tests/unit`.

However, `pytest tests/unit -q` can still import modules with database engine side effects. This is a connection-risk boundary for future changes.

### 5.3 Missing unit tests

Add tests for:

- Critical DQ rule SQL conditions.
- Warning DQ missing/null/blank conditions.
- Duplicate partition behavior.
- Business exception conditions.
- Reject grouping and primary-rule priority.
- Fact candidate classification.
- Invalid date, quantity, price and mapping cases.
- Missing UNKNOWN customer member.
- Product special-item classification.
- Reprocessing overlay semantics.
- Reprocessing already-in-Fact behavior.
- Reprocessing lifecycle updates.
- Source file hash reuse and failed retry behavior.
- Invalid `PIPELINE_ENV`.
- Default environment behavior.
- Explicit production opt-in behavior.
- SQLAlchemy URL creation with missing variables.

Add synthetic pure-Python fixtures without SQL Server.

### 5.4 Fixed integration test state

The integration suite depends on fixed:

- ETL run IDs.
- RawRecordIDs.
- Existing staging rows.
- Existing dimensions.
- Existing correction state.

It has no fixture setup or cleanup. This is not reproducible by CI and should not be merged as a setup-validation mechanism.

## 6. Critical issues

### C1 – Production default environment

`PIPELINE_ENV` defaults to `PRODUCTION`. Standalone ingestion and DQ modules can target production schemas when the variable is omitted.

Recommendation: require explicit environment or default to TEST.

### C2 – Setup scripts omit existing Data Mart objects

Production and TEST setup scripts do not create all existing mart views represented in the full SQL dump.

Recommendation: add all existing views or clearly mark setup as core-objects-only.

### C3 – Setup scripts omit indexes

Setup scripts omit indexes that support run IDs, raw IDs, source files and Fact lookups.

Recommendation: add or validate required indexes.

### C4 – Existing-object drift is not detected

`OBJECT_ID` only checks object existence. Missing or incorrect columns/types/constraints are skipped.

Recommendation: validate exact required columns and fail rather than silently skip incompatible objects.

### C5 – TEST setup is not a reusable test database bootstrap

The script creates an object set but no synthetic fixture setup/cleanup or live verification.

Recommendation: separate setup DDL from integration fixture lifecycle.

## 7. Recommended fixes, prioritized

### P0 – Before merge

1. Change the environment-default design.
2. Add explicit production opt-in.
3. Prevent standalone modules from defaulting to production.
4. Split setup script claims into `core setup` versus `full reproduction`.
5. Do not merge setup scripts as production migration scripts unless live drift and rollback are designed.

### P1 – Before live SQL validation

1. Add all missing mart views.
2. Add essential indexes.
3. Add exact column/type validation for existing objects.
4. Add TEST reprocessing lifecycle foreign key to reprocessing run.
5. Make staging nullability consistent across TEST and production.
6. Validate exactly one UNKNOWN customer member.
7. Add setup-only SQL transaction/savepoint guidance or an explicit disposable-database requirement.

### P2 – Test quality

1. Add synthetic unit tests for DQ SQL logic.
2. Add Fact and reprocessing classification tests.
3. Add environment and database URL tests.
4. Replace fixed integration fixtures with setup/cleanup fixtures.
5. Add an integration smoke test that only verifies schema shapes in TEST.

### P3 – Documentation

1. Add a SQL object and migration status table.
2. Mark setup scripts as bootstrap scripts until live validation is complete.
3. Add exact DDL execution order and expected verification queries.
4. Document the production opt-in variable.

## 8. Merge recommendation

**REQUEST CHANGES**

The CI and unit tests are legitimate and passed, but they do not validate SQL Server DDL. The setup scripts should not be merged as a complete reproduction until:

- the environment default is made fail-safe,
- all important existing views are included,
- required indexes are included,
- setup drift is detected,
- TEST staging nullability and lifecycle columns are reconciled,
- the scripts are validated against a disposable SQL Server TEST database.

## 9. Remediation status

### 9.1 Fixed from the static review

| Finding | Status |
|---|---|
| Production default environment | Fixed. `PIPELINE_ENV` is required and no longer defaults to production. |
| Production explicit opt-in | Fixed. Production also requires `ALLOW_PRODUCTION=YES`. |
| Missing environment variable | Fixed. Missing value raises a clear `ValueError`. |
| Invalid environment value | Fixed. Invalid values remain rejected. |
| TEST-only schema mapping | Fixed. TEST maps only to staging_test, etl_test, dw_test, and mart_test. |
| Database engine import safety | Improved. [src/database.py](/d:/WorkSpace/DataQuality-ETL-Pipeline/src/database.py) creates no engine until database variables are available and never connects during import. |
| Missing production mart views | Fixed in setup scripts: daily, product, country and DQ summary names are now covered. |
| Missing TEST mart views | Fixed in setup scripts: daily, product, country and DQ summary names are now covered. |
| Missing supported indexes | Fixed for the existing staging, ETL, Fact, reject and correction query patterns. |
| TEST/prod staging nullability | Aligned for `SourceSheet`, `SourceRowNumber`, and `SourceFileID` in the core current ingestion path. |
| Existing-object compatibility | Improved. Required columns and key/fact types now cause setup to stop with an explicit error. |
| TEST reprocessing run FK | Fixed. `ReprocessedETLRunID` references `etl_test.ETLExecutionLog`. |
| UNKNOWN member validation | Improved. Key 0 must exist once and have `CustomerID='UNKNOWN'` and `IsUnknown=1`. |

### 9.2 Not yet verified

The following cannot be marked passed by this remediation:

- SQL script execution against SQL Server.
- View binding and runtime query results.
- Live constraint/foreign-key compatibility.
- Rerun behavior.
- Integration fixture setup and cleanup.
- Index query-plan benefit.
- SQL Server identity/seed behavior.

These items require a disposable TEST database and an authorized SQL Server validation run.

### 9.3 Updated merge recommendation

For this static remediation pass:

**APPROVE WITH CONDITIONS**

Conditions before merge:

1. Confirm the branch CI run passes after the environment and SQL changes.
2. Confirm no integration test or pipeline behavior was unintentionally changed.
3. Perform the disposable SQL Server validation plan if database infrastructure is available.
4. Update or remove setup claims if live SQL validation finds drift.

This approval status is not SQL Server validation evidence.

### 9.4 CI remediation verification

- A post-remediation GitHub Actions run failed because `src/database.py` exposed `engine=None`, preventing unit tests from patching `engine.begin`.
- This was corrected with a non-connecting unavailable-engine placeholder.
- The latest PR CI run completed successfully:
  - Run: https://github.com/ngochao2005/DataQuality-ETL-Pipeline/actions/runs/51959590186
  - Result: success
  - Unit tests: 50 database-independent tests
  - Python compilation: success
- No integration tests or SQL Server operations are included in this run.

# Testing Guide

## Unit tests

Unit tests should run without a database write.

```powershell
.\.venv\Scripts\pytest.exe tests/unit -q
```

or:

```powershell
pytest tests/unit -q
```

Existing unit areas:

- Environment configuration.
- Ingestion value conversion and workbook validation.
- Orchestrator lifecycle and status classification.

## Integration tests

Integration tests are disabled by default.

Before enabling them, confirm that the target database is a dedicated TEST database and `PIPELINE_ENV=TEST`.

```powershell
$env:PIPELINE_ENV = "TEST"
$env:RUN_INTEGRATION_TESTS = "1"
pytest tests/integration -q
Remove-Item Env:RUN_INTEGRATION_TESTS
Remove-Item Env:PIPELINE_ENV
```

Integration tests may verify database state. Agents must not run them unless explicitly authorized.

## Fixed integration fixtures

The integration suite currently uses fixed ETL run IDs and fixed TEST records. It should be considered state-dependent until setup and cleanup are made explicit.

Do not assume the integration database is reproducibly initialized by pytest. Inspect fixed fixture IDs and any required rows before enabling integration tests.

## Missing coverage and recommended fixtures

The current unit suite does not directly exercise data-quality rule SQL, dimension/fact classification, or reprocessing classification. Recommended additions:

- Synthetic records for each DQ001-DQ012 condition.
- Synthetic staging rows with missing, blank, malformed, cancellation, negative and zero values.
- Synthetic dimension mappings for present and missing date/product/country keys.
- Synthetic correction records that replace only selected raw fields.
- Synthetic duplicate groups with stable RawRecordIDs.

Integration fixtures should create isolated TEST rows and remove or rollback only those rows. Fixed production-like IDs and fixed database state should not be prerequisites for unit tests.

Current integration modules:

- `test_database_connection.py`
- `test_incremental_fact_load.py`
- `test_incremental_idempotency.py`
- `test_reprocessing_outcomes.py`

## Safety

- Never run integration tests against `staging`, `etl`, `dw`, or `mart`.
- Never run the original source workbook automatically.
- Never claim pass/fail status unless the command was executed.
- Integration test setup or teardown must not affect production.

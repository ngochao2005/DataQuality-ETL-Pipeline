# Testing Guide

## Unit tests

Unit tests should run without a database write.

`tests/unit/conftest.py` forces `PIPELINE_ENV=TEST` and
`ALLOW_PRODUCTION=NO`, even when the invoking shell has different values. Unit
tests use fakes/mocks or subprocesses and must not open SQL Server connections.

```powershell
.\.venv\Scripts\pytest.exe tests/unit -q
```

or:

```powershell
pytest tests/unit -q
```

Existing unit areas:

- Environment configuration.
- TEST/PRODUCTION schema selection and Production opt-in.
- Ingestion selection, workbook validation, file-level failure summaries, and
  run-state guards.
- Candidate SQL contracts, Fact outcome and insert verification contracts.
- Correction lifecycle, approval metadata, explicit-ID reprocessing, and
  transaction rollback behavior using synthetic fakes.
- Orchestrator lifecycle, status classification, and step status guards.

Static SQL assertions and mocked execution do not prove SQL Server syntax,
constraints, lock behavior, or database runtime behavior.

## Database authentication

`src.database` supports two explicit authentication modes:

- `DB_AUTH_MODE=windows` is the default and uses the current Windows process
  identity through ODBC Integrated Authentication. Keep
  `DB_TRUSTED_CONNECTION=yes`; do not set SQL credentials in this mode.
- `DB_AUTH_MODE=sql` uses `DB_USERNAME` and `DB_PASSWORD` through SQL Server
  Authentication. This mode is accepted only when `PIPELINE_ENV=TEST`. Inject
  the password from an approved local or CI secret store; never paste it into
  shared output, documentation, or a committed file. The application does not
  fall back between modes.

The existing physical connection guard still requires `DataQualityDB`, and
the integration-test preflight still rejects `USER_NAME() = 'dbo'`. Selecting
SQL authentication does not provision a login, grant permissions, establish
least privilege, or verify that the SQL Server instance uses Mixed Mode.

## Integration tests

Integration tests are disabled by default.

Before enabling them, confirm that the target database is a dedicated TEST database and `PIPELINE_ENV=TEST`.

```powershell
$env:PIPELINE_ENV = "TEST"
$env:ALLOW_PRODUCTION = "NO"
$env:DB_AUTH_MODE = "windows"
$env:RUN_INTEGRATION_TESTS = "1"
pytest tests/integration -q
Remove-Item Env:RUN_INTEGRATION_TESTS
Remove-Item Env:PIPELINE_ENV
Remove-Item Env:ALLOW_PRODUCTION
```

For a DBA-provisioned TEST SQL login, set `DB_AUTH_MODE=sql` and inject
`DB_USERNAME`/`DB_PASSWORD` using the approved secret mechanism in that same
process. Remove the credential variables when returning to Windows mode.
Integration tests remain disabled unless explicitly opted in and must run as a
non-`dbo` principal with separately reviewed TEST-only permissions.

Integration tests may verify database state. Agents must not run them unless explicitly authorized.

## Isolated integration fixtures

Integration fixtures use unique run IDs and synthetic TEST source rows. Their
cleanup registry only targets rows explicitly registered by the fixture. The
tests still depend on a correctly provisioned TEST database and are not part of
the database-independent unit suite.

## Remaining coverage limits and recommended fixtures

The current unit suite does not execute data-quality SQL or prove dimension/Fact
classification against SQL Server. Recommended future coverage includes:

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

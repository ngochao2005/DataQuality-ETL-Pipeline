# AGENTS.md

## Project purpose

This repository implements an end-to-end Microsoft SQL Server data quality and ETL pipeline for the Online Retail II dataset.

It is an existing project. Preserve implemented behavior and do not rebuild or rename modules, folders, tables, schemas, or SQL objects without an explicit requirement.

## Architecture

The primary flow is:

1. Discover XLSX files under `data/raw`.
2. Calculate a SHA-256 file hash and register the file in the ETL metadata schema.
3. Read workbook sheets and insert raw values into staging.
4. Run critical data quality validation.
5. Run warning validation.
6. Detect exact duplicates.
7. Detect business exceptions.
8. Load dimensions incrementally.
9. Load valid fact rows incrementally and quarantine invalid rows.
10. Optionally reprocess approved TEST corrections.
11. Expose monitoring and sales views through the mart schema.

For the implemented module order, inspect `src/orchestrator.py`.

## Technology

- Python
- Pandas
- OpenPyXL
- SQLAlchemy
- pyodbc
- Microsoft SQL Server
- T-SQL
- pytest

Database name: `DataQualityDB`.

Production schemas:

- `staging`
- `etl`
- `dw`
- `mart`

TEST schemas:

- `staging_test`
- `etl_test`
- `dw_test`
- `mart_test`

## Repository map

- `src/`: Python implementation.
- `tests/unit/`: unit tests.
- `tests/integration/`: database integration tests.
- `sql/DATA_ETL.sql`: production-oriented SQL object script.
- `sql/Full_SQL.sql`: full database script/dump with production and TEST objects.
- `data/raw/`: real source XLSX files.
- `data/test/`: TEST workbook fixtures.
- `data/test_ingestion/`: ingestion smoke-test workbook.
- `docs/`: profiling, architecture, data dictionary, and operational documentation.
- `reports/`: generated profiling/anomaly reports.
- `scripts/`: test/workbook helper scripts.
- `.env`: local database configuration. Never read or expose secret values.

Repository-specific cautions:

- `src/ingest_test_data.py` is a legacy test-ingestion module. It uses a staging shape different from the current `src/ingest_to_staging.py` implementation and has not been normalized to `SourceFileID`/`ETLSourceFiles` lifecycle behavior. Inspect it carefully before use.
- `src/ingest_to_staging.py.bak` is a backup file, not an entry point.
- Standalone modules under `src/` for profiling or dataset inspection are analysis utilities, not part of the orchestrated pipeline unless the orchestrator imports them.

## Agent working process

1. Inspect relevant code and existing tests before editing.
2. Search for existing helpers or SQL objects instead of duplicating them.
3. Preserve user changes and do not overwrite unrelated files.
4. Make the smallest complete change.
5. Update directly related documentation.
6. Run the smallest relevant read-only or unit-test command.
7. Report what was not verified.

Do not assume that a module name, comment, or SQL object proves the implementation is correct. Verify actual implementation and constraints.

## Database safety

Never:

- Connect to SQL Server unless the task explicitly approves a read-only or test operation.
- Execute `DROP`, `TRUNCATE`, destructive `DELETE`, or full scripts against production.
- Run `DATA_ETL.sql` or `Full_SQL.sql` blindly.
- Run ingestion against `data/raw/online_retail_II.xlsx`.
- Use production data in integration tests.
- Expose `.env` values, passwords, connection strings, or tokens.
- Modify environment variables for an unauthorized database test.

Required for integration tests:

- Verify `PIPELINE_ENV=TEST`.
- Use TEST schemas only.
- Use fixed TEST fixtures or isolated cleanup.
- Keep test database setup and cleanup explicit.

The current orchestrator, fact loader, and rejected-record reprocessor have TEST-only guards. Do not remove guards casually.

`PIPELINE_ENV` is required and has no PRODUCTION default. Production requires both `PIPELINE_ENV=PRODUCTION` and `ALLOW_PRODUCTION=YES`.

## Python standards

- Follow existing Python style and module structure.
- Prefer parameterized SQLAlchemy `text()` queries.
- Keep raw staging values unmodified.
- Preserve transactions using `engine.begin()`.
- Return useful dictionaries/summaries from processing functions.
- Catch specific exceptions where practical.
- Use logging for operational events and reserve print for existing CLI output.
- Do not add dynamic SQL from user input.
- Do not silently swallow exceptions.
- Use `UUID` validation where ETL run IDs are accepted.

## SQL standards

- Qualify objects with the selected environment schema.
- Use bound parameters instead of string interpolation.
- Use temp tables for complex batch classification only when appropriate.
- Preserve primary keys, foreign keys, unique constraints, and check constraints.
- Inspect existing SQL scripts and live object definitions before migration changes.
- Do not propose migrations that rename or drop existing objects.
- Mark live-object facts as `UNVERIFIED` until read-only metadata verifies them.

## Testing

Activate the virtual environment only in a local shell.

Unit tests:

```powershell
.\.venv\Scripts\pytest.exe tests/unit -q
```

If pytest is already on PATH:

```powershell
pytest tests/unit -q
```

Default test discovery is safe for unit tests, but integration tests are skipped unless explicitly enabled.

Integration tests:

```powershell
$env:PIPELINE_ENV = "TEST"
$env:RUN_INTEGRATION_TESTS = "1"
pytest tests/integration -q
Remove-Item Env:RUN_INTEGRATION_TESTS
Remove-Item Env:PIPELINE_ENV
```

Only run integration tests when the agent is explicitly authorized and the target database is confirmed TEST-only.

Do not run tests that import `src.database` until database configuration and target environment are understood.

## Git workflow

- Inspect `git status` before changes when a Git repository is present.
- Never stage or commit without a direct request.
- Never reset, checkout, stash, or discard changes.
- Preserve existing modifications.
- Review `git diff --stat` and `git diff --` after changes.

If no `.git` directory exists, report that the repository is not currently a Git working tree and do not initialize one.

## Definition of Done

A change is complete only when:

- Existing behavior is preserved.
- Relevant unit tests pass or a clear limitation is reported.
- Database safety rules are respected.
- Documentation is accurate and no secret is exposed.
- Markdown and frontmatter are readable.
- No source or SQL file was changed unintentionally.

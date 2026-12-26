# Copilot instructions

Follow [AGENTS.md](../AGENTS.md) as the shared repository policy.

## Project-specific expectations

- Inspect actual implementation before changing or documenting behavior.
- Use `src/orchestrator.py` as the source of truth for pipeline step order.
- Use `src/config.py` for environment/schema selection.
- Preserve raw source values in staging.
- Keep TEST and production schema routing separate.
- Treat `sql/DATA_ETL.sql` and `sql/Full_SQL.sql` as existing implementation artifacts; do not execute them without explicit authorization.

## Coding constraints

- Parameterize SQLAlchemy queries.
- Preserve existing function signatures unless the task explicitly requires a change.
- Keep data-quality violations and business exceptions separate.
- Preserve `ETLRunID` lineage through ingestion, validation, fact, reject, and reprocessing.
- Do not change existing table or column names.
- Do not infer live database objects without metadata verification.

## SQL constraints

- Never add `DROP`, `TRUNCATE`, destructive `DELETE`, or `UPDATE` migration SQL as an agent convenience.
- Never run the original Excel dataset or pipeline automatically.
- Before SQL changes, identify production and TEST schema impact.
- For new objects, use the least disruptive migration and document rollback considerations.

## Testing

- Add focused unit tests for behavior changes.
- Add integration tests only for verified TEST database behavior.
- Never weaken TEST environment guards.
- Integration tests must assert `PIPELINE_ENV == "TEST"` and must not depend on production records.

## Review process

Before finishing:

1. Inspect the diff.
2. Confirm no `.env` values are included.
3. Confirm no existing source/SQL files were unintentionally modified.
4. Confirm no database operation was performed.

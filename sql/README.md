# SQL setup scripts

These scripts are clean setup definitions for the existing project. They do not execute or modify a live database.

## Available scripts

- `production_setup.sql`: creates the production `staging`, `etl`, `dw`, and `mart` objects.
- `test_setup.sql`: creates the isolated `staging_test`, `etl_test`, `dw_test`, and `mart_test` objects.

Run a script only after selecting `DataQualityDB`, reviewing its output, and having explicit authorization to create objects in the target environment.

Set `PIPELINE_ENV=TEST` for TEST setup and pipeline validation.
Production setup or production pipeline execution requires explicit `PIPELINE_ENV=PRODUCTION` and `ALLOW_PRODUCTION=YES`.

## Safety

- Do not run setup scripts against production unless a review and migration process explicitly approves it.
- Do not run `Full_SQL.sql`.
- `Full_SQL.sql` is intentionally excluded from Git. It is a machine-specific database dump and is not a reusable migration artifact.
- The setup scripts do not drop, truncate, delete, or overwrite existing objects.
- Existing objects are left unchanged.
- Existing required objects are checked for required columns and key/fact types.
- If an existing object is missing a required dependency or has an incompatible key/fact type, the script throws an error instead of silently continuing.

## Reproduction order

1. Use SQL Server Management Studio or `sqlcmd` in a TEST database.
2. Run `test_setup.sql`.
3. Review created objects and constraints.
4. Run unit tests locally.
5. Only when production provisioning is approved, review and execute `production_setup.sql`.

No SQL script is executed by GitHub Actions.

## Known limitations

- SQL Server execution has not been performed during repository remediation.
- Existing-object compatibility checks are static and cover required names and key/fact types; they do not replace live schema validation.
- Views and indexes should be inspected on a disposable TEST database before production use.

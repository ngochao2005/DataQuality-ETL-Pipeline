# Database Setup

## Database

Database name: `DataQualityDB`.

The project is designed for a SQL Server instance with separate production and TEST schemas.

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

## Existing SQL files

- `sql/test_setup.sql`: clean TEST setup script.
- `sql/production_setup.sql`: clean production setup script.
- `sql/README.md`: setup safety and reproduction instructions.
- `sql/Full_SQL.sql`: local-only machine-specific full dump. It is excluded from Git and is not a reusable migration script.

## Environment selection

`PIPELINE_ENV` has no implicit default.

- `PIPELINE_ENV=TEST` maps to `staging_test`, `etl_test`, `dw_test`, and `mart_test`.
- `PIPELINE_ENV=PRODUCTION` is allowed only with `ALLOW_PRODUCTION=YES`.
- Missing or invalid environment values raise a clear configuration error.

CI always uses TEST. Unit tests must not connect to SQL Server.

Both scripts can contain create and alter statements. They must not be executed blindly.

Before a database change:

1. Identify exact target schemas and objects.
2. Inspect existing object definitions.
3. Use TEST for DDL validation.
4. Review dependencies and constraints.
5. Make a least-destructive migration plan.
6. Verify rollback and data impact.

## Agent restrictions

Do not:

- Connect to SQL Server for this repository-governance task.
- Run database scripts.
- Execute `CREATE`, `ALTER`, `DROP`, or `TRUNCATE` production statements.
- Delete or update production records.
- Read or disclose `.env`.

Read-only SQL metadata is allowed only when explicitly requested and approved.

## UNVERIFIED

The live database object inventory is UNVERIFIED. SQL scripts document intended or previously deployed objects, not a verified live state.

The following local setup command is documented for agent use, but dependency installation and database setup have not been executed during this review:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

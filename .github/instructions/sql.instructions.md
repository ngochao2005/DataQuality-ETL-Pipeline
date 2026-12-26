---
applyTo: "sql/**/*.sql"
---

# SQL instructions

- Inspect `DATA_ETL.sql` and `Full_SQL.sql` before adding or changing SQL.
- Preserve existing schemas and object names.
- Clearly distinguish production and TEST objects.
- Use T-SQL compatible with the existing SQL Server project.
- Do not create destructive full scripts.
- Never propose or execute `DROP` or `TRUNCATE` for production objects.
- Never include credentials or local file paths tied to personal machines.
- Use bound parameters in Python callers; do not interpolate external values.
- Preserve foreign keys, unique constraints, check constraints, and indexes.
- Mark live database metadata as unverified until read-only inspection is performed.

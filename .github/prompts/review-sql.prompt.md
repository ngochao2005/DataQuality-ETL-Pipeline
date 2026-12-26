---
description: Review existing or proposed T-SQL safely
---

Before reviewing:

- Identify production and TEST schemas.
- Inspect existing object names and constraints.
- Identify destructive or blind operations.
- Check foreign keys, unique constraints, indexes, and transaction boundaries.
- Separate verified code facts from live-database assumptions.

Do not execute SQL or suggest running a full script for review.

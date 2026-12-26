---
description: Implement a focused feature in the existing ETL repository
---

Inspect the relevant module, existing tests, SQL objects, and documentation.

Implement the smallest change that preserves the current architecture:

- Use existing environment and schema configuration.
- Preserve ETL run lineage.
- Preserve raw staging values.
- Keep TEST/production separation intact.
- Add or update focused tests.
- Update directly related documentation.

Do not run pipeline or integration database operations unless explicitly authorized. Before finishing, summarize changed files and verification performed.

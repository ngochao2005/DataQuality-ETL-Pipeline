---
description: Diagnose and fix a bug in the existing pipeline
---

Reproduce or infer the bug from code and tests only.

- Identify the actual root cause.
- Inspect direct dependencies and existing test coverage.
- Make the smallest fix that does not change unrelated behavior.
- Add a focused regression test.
- Check transaction, idempotency, and environment implications.
- Do not alter production data or execute the pipeline.

Report the evidence, fix, test command, and any unverified behavior.

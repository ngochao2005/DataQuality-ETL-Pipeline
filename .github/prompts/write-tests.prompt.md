---
description: Add focused pytest coverage
---

Inspect the existing unit and integration test structure.

- Prefer unit tests for pure behavior.
- Use mocks for external database dependencies only in unit tests.
- Integration tests must use TEST schemas and explicit environment guards.
- Do not add dependencies on the original dataset.
- Do not add database writes to default unit test runs.

State the exact pytest command needed for verification.

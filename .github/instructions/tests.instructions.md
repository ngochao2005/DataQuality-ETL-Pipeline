---
applyTo: "tests/**/*.py"
---

# Test instructions

- Use existing pytest fixtures and test conventions.
- Unit tests must not perform database writes.
- Integration tests must be skipped unless `RUN_INTEGRATION_TESTS=1`.
- Integration tests must assert `PIPELINE_ENV == "TEST"`.
- Use TEST schemas only.
- Prefer fixed TEST IDs and explicit cleanup when creating database state.
- Do not add tests that depend on the real Excel dataset.
- Do not use production data or production schemas.
- Report database test limitations rather than claiming pass status without execution.

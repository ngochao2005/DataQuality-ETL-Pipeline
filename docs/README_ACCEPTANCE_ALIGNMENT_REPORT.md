# README Acceptance Alignment Report

- **Date:** 2026-12-29
- **Changed file:** `README.md` (no Python code, SQL scripts, tests, database permissions, or pipeline data were modified).
- **Reference:** [FINAL_PROJECT_ACCEPTANCE_REPORT.md](file:///d:/WorkSpace/DataQuality-ETL-Pipeline/docs/FINAL_PROJECT_ACCEPTANCE_REPORT.md)

## Summary of Changes in `README.md`

1. **Incremental loading / DQ012 section:** Updated the statement claiming duplicate/reprocessing behaviors had not been verified against live SQL Server to reflect coverage by both unit tests and TEST-schema integration tests on `DataQualityDB`.
2. **Data Mart / Dashboard section:** Replaced outdated "blocked until preflight" wording with clear status that the Streamlit dashboard live launch has not yet been verified against `mart_test`.
3. **Testing section:**
   - Removed the outdated `BLOCKED` notice and "fresh runtime evidence ... not currently available" statement.
   - Recorded verified results: `411 passed in 5.97s` (unit tests), `16 passed in 2.92s` (integration tests on `DataQualityDB` TEST schemas under non-`dbo`, non-`sysadmin` SQL login `etl_test_runner`).
   - Clarified **46 object-level TEST grants** provisioned successfully, and explicitly explained that the **232-name `sys` list** is a read-only metadata allowlist used by `THROW 51018` security checks, **not** 232 granted permissions.
   - Recorded that **5 representative Production objects** were checked with no effective `SELECT`/`INSERT`/`UPDATE`/`DELETE` access (explicitly noting this is a sample, not an audit of all Production objects).
4. **Running section:** Removed the outdated statement that the current local TEST target had not been verified.
5. **Current limitations section:** Clearly separated verified TEST runtime, unverified Production runtime, sampled Production isolation check (5 objects), and unverified live dashboard launch.

## Contradiction Review

- No remaining claims in `README.md` state that integration tests are `BLOCKED` or that live TEST SQL Server behavior is unverified.
- All architecture diagrams, setup instructions, safety warnings, and `ALLOW_PRODUCTION=YES` requirements remain preserved.

## Final Polish Pass

- Restored the explicit unit-test command `.\.venv\Scripts\pytest.exe tests/unit -q` in the Testing section of `README.md`.
- Added explicit prerequisites for running integration tests (`PIPELINE_ENV=TEST`, `ALLOW_PRODUCTION=NO`, `RUN_INTEGRATION_TESTS=1`, and local secure configuration for `etl_test_runner`).
- Clarified in the Running section that `etl_test_runner` is a TEST-only principal and credentials must come from an approved local secret mechanism, with no passwords in commands or documentation.

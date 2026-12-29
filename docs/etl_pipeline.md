# ETL Pipeline

## Entry point

The orchestrator entry point is `src/orchestrator.py::run_pipeline()`.

The orchestrator and shared ETL modules resolve schema identifiers through
`src.config` for TEST and PRODUCTION. PRODUCTION requires
`PIPELINE_ENV=PRODUCTION` and `ALLOW_PRODUCTION=YES`; this opt-in is checked
when configuration is imported. The fact loader is shared across those
environments. Correction and reprocessing modules remain TEST-only and are not
called by the orchestrator. Static support does not establish live database
compatibility, permissions, or Production runtime readiness.

## Step sequence

1. `create_etl_run()`
2. `src.ingest_to_staging.main(etl_run_id)`
3. `src.validate_data_quality.run_validation(etl_run_id)`
4. `src.validate_data_quality_warnings.run_warning_validation(etl_run_id)`
5. `src.detect_duplicates.run_duplicate_detection(etl_run_id)`
6. `src.detect_business_exceptions.run_business_exception_detection(etl_run_id)`
7. `src.load_dimensions_incremental.load_dimensions_incremental(etl_run_id)`
8. `src.load_fact_incremental.load_incremental_fact(etl_run_id)`
9. Central finalization through `finalize_etl_run()`

If ingestion finds no newly loaded records, downstream processing is skipped.
The orchestrator records this as persisted `SUCCESS` with the returned summary
outcome `NO_NEW_DATA`; the database's existing RunStatus constraint does not
need a new enum value. The orchestrator is the sole owner of ETL Run finalization.
All normal run-scoped ingestion, validation, dimension, duplicate, exception,
and Fact operations require `RunStatus='RUNNING'`. They query that ETL log row
with SQL Server `UPDLOCK, HOLDLOCK` hints inside the step transaction, so
finalization should wait for an in-flight step and a finalized run should be
rejected on a subsequent call. This locking behavior still requires runtime
verification against SQL Server.

## Ingestion

- Supported format: XLSX only.
- Required columns: Invoice, StockCode, Description, Quantity, InvoiceDate, Price, Customer ID, Country.
- Batch size: 10,000 staging rows.
- Source files are identified by SHA-256 hash.
- Existing `LOADED` files are skipped.
- File processing uses one `engine.begin()` transaction.
- Raw values are converted to strings without business interpretation.

## Idempotency

Multiple protections exist:

- SHA-256 source-file registration.
- Duplicate staging rows are marked by exact eight-column partition.
- Fact has unique `RawRecordID`.
- Fact candidates exclude existing Fact and Reject records.
- Reprocessing checks for existing Fact records.

Agents should not remove these safeguards as an optimization unless replacement behavior is tested.

## Reprocessing

`src/reprocess_rejected_records.py` is TEST-only.

It reads approved corrections from `etl_test.ETLRejectCorrections`, overlays corrected values on raw staging values, revalidates dimensions and values, inserts into Fact, and updates Reject/Correction lifecycle fields in one transaction.

TEST corrections are managed through `src.reject_corrections`. The module
supports DRAFT creation, update and cancellation, operator-attributed approval,
restricted reject transitions, and read-only lifecycle getters. Approval uses
`TEST_OPERATOR_ID` only as an audit attribution; it is not authenticated
authorization. Only the explicit-ID reprocessor may transition a reject to
`RESOLVED` or mark a correction `APPLIED`. See
`docs/rejected_record_reprocessing.md` for the lifecycle and limitations.

## Environment support

| Module group | TEST | PRODUCTION | Evidence |
| --- | --- | --- | --- |
| Orchestrator | Supported by configuration | Supported by configuration | Unit-mocked flow; no database runtime |
| Ingestion, validations, duplicate and business exception detection | Supported by configuration | Supported by configuration | Schema identifiers are config-derived; setup scripts define matching objects |
| Dimension and Fact loaders | Supported by configuration | Supported by configuration | Dynamic schema identifiers and static DDL review; no database runtime |
| Correction and rejected-record reprocessing | Supported | Not supported | Explicit TEST-only guards and TEST schema references |
| Legacy `ingest_test_data.py` | TEST-only | Not supported | Explicit TEST guard and hardcoded TEST table |

## Known limitations

- No Production SQL Server connection or end-to-end execution has been verified.
- Existing live database objects may differ from the setup scripts; setup scripts do not substitute for live metadata inspection.
- PRODUCTION requires `PRODUCTION_SOURCE_FILES`, an explicit comma-separated list of existing `.xlsx` filenames directly under `data/raw`. Missing, empty, path-containing, duplicate, unsupported, or nonexistent entries fail before ingestion. Multiple explicitly selected files remain supported. TEST selection and optional TEST directory discovery are unchanged.
- Fact outcomes are `SUCCESS` / `FACTS_LOADED` when every candidate is loaded, `PARTIAL_SUCCESS` / `LOADED_WITH_REJECTS` when loaded and quarantined records coexist, `PARTIAL_SUCCESS` / `ALL_CANDIDATES_QUARANTINED` when every candidate is quarantined, and `NO_NEW_DATA` / `NO_CANDIDATES` when no Fact candidates exist. The orchestrator maps the latter to persisted ETL RunStatus `SUCCESS` with returned outcome `NO_NEW_DATA`. Exceptions and steps that report `FAILED` produce persisted `FAILED`.
- Fact loaded count comes from RawRecordIDs captured by the Fact INSERT statement's `OUTPUT INTO` clause. The same transaction compares that set to all valid classified candidate IDs and checks persisted dimension keys and business values. This is statement-level evidence, but live SQL Server and trigger behavior remain unverified.
- No scheduler or retry framework is implemented.
- There is no step-level timing table.
- The full live database and result counts are UNVERIFIED.
- `SourceRecordCount` and staging `LoadedRecordCount` describe ingestion counts, while Fact loaded/rejected counters describe fact-load classification. Their meanings must not be assumed to be interchangeable in dashboards or future counter changes.

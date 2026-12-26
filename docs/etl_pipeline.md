# ETL Pipeline

## Entry point

The orchestrator entry point is `src/orchestrator.py::run_pipeline()`.

The fact, reprocessing, and orchestrator modules currently enforce TEST-only execution. Agents must not remove these guards without an explicit feature change and a verified production design.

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

## Known limitations

- The production path is not complete in the tested implementation.
- No scheduler or retry framework is implemented.
- There is no step-level timing table.
- The full live database and result counts are UNVERIFIED.
- `SourceRecordCount` and staging `LoadedRecordCount` describe ingestion counts, while Fact loaded/rejected counters describe fact-load classification. Their meanings must not be assumed to be interchangeable in dashboards or future counter changes.

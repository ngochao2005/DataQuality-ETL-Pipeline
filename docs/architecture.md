# Architecture

## Current implementation

The project uses Python modules for orchestration and T-SQL for batch classification and loading. SQL Server is the operational database.

```mermaid
flowchart TD
    A[XLSX source files] --> B[Discover and hash files]
    B --> C[ETLSourceFiles]
    B --> D[RawRetailTransactions staging]
    D --> E[Critical DQ DQ001-DQ004]
    D --> F[Warning DQ DQ005-DQ007]
    D --> G[Duplicate detection DQ012]
    D --> H[Business exceptions DQ008-DQ011]
    D --> I[Incremental dimensions]
    I --> J[Incremental fact and quarantine]
    J --> K[FactRetailTransactions]
    J --> L[ETLRejectRecords]
    L --> M[Approved TEST corrections]
    M --> K
    K --> N[mart SQL views]
```

## Primary modules

- `src/config.py`: environment and schema mapping.
- `src/database.py`: SQLAlchemy engine.
- `src/ingest_to_staging.py`: source discovery, hash registration, raw staging ingestion.
- `src/validate_data_quality.py`: critical DQ001-DQ004.
- `src/validate_data_quality_warnings.py`: warning DQ005-DQ007.
- `src/detect_duplicates.py`: duplicate DQ012.
- `src/detect_business_exceptions.py`: DQ008-DQ011.
- `src/load_dimensions_incremental.py`: dimension loading.
- `src/load_fact_incremental.py`: fact loading and reject quarantine.
- `src/reprocess_rejected_records.py`: TEST-only corrected-record reprocessing.
- `src/orchestrator.py`: environment-configured 7-step orchestrator and sole
  owner of ordinary ETL Run finalization.

## Data flow

1. `run_pipeline()` creates an ETL run.
2. Ingestion registers source files and writes staging records.
3. Critical validation records reject candidates.
4. Warning validation records completeness metrics.
5. Duplicate detection records excess exact duplicates.
6. Business exception detection records warning exceptions.
7. Dimensions are loaded incrementally.
8. Fact candidates are classified, quarantined or inserted.
9. The orchestrator finalizes the ETL run.

Source line lineage is preserved through `SourceFileID`, `SourceSheet`, `SourceRowNumber`, and `RawRecordID`.

## Environment behavior and verification limits

- `src.config` requires `PIPELINE_ENV`; TEST maps only to the `_test` schemas.
- PRODUCTION additionally requires `ALLOW_PRODUCTION=YES` and an explicit
  `PRODUCTION_SOURCE_FILES` allowlist for source ingestion.
- Correction and rejected-record reprocessing remain TEST-only.
- Normal run-scoped modules require an ETL Run in `RUNNING` status. The
  Orchestrator finalizes the run once as `SUCCESS`, `PARTIAL_SUCCESS`, or
  `FAILED`.
- Live database object inventory, constraints/indexes, permissions, locking,
  row counts and view definitions remain UNVERIFIED.
- Production code-path support and unit tests do not establish Production
  runtime readiness.

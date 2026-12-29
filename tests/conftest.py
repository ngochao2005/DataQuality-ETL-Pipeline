
import sys
import os
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text


os.environ.setdefault("PIPELINE_ENV", "TEST")
os.environ.setdefault("ALLOW_PRODUCTION", "NO")

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture
def integration_run_id():
    """Create a unique ETLRunID for one integration test invocation."""

    return str(uuid.uuid4())


@pytest.fixture
def synthetic_invoice_prefix(integration_run_id):
    """Create a collision-resistant invoice prefix tied to the test Run ID."""

    suffix = integration_run_id.replace("-", "")[:12]
    return f"TEST_VALIDATION_{suffix}"


@pytest.fixture
def cleanup_owned_test_rows():
    """Create an exact-ownership cleanup registry for integration fixtures."""

    cleanup_runs = []
    cleanup_raw_ids = []
    cleanup_source_ids = []
    cleanup_correction_ids = []

    def register_run(run_id):
        if not run_id:
            raise RuntimeError("Cleanup requires a non-empty ETLRunID.")
        run_id = str(run_id)
        if run_id not in cleanup_runs:
            cleanup_runs.append(run_id)

    def register_raw_ids(*raw_ids):
        for raw_id in raw_ids:
            if raw_id is not None and int(raw_id) not in cleanup_raw_ids:
                cleanup_raw_ids.append(int(raw_id))

    def register_source_ids(*source_ids):
        for source_id in source_ids:
            if source_id is not None and int(source_id) not in cleanup_source_ids:
                cleanup_source_ids.append(int(source_id))

    def register_correction_ids(*correction_ids):
        for correction_id in correction_ids:
            if (
                correction_id is not None
                and int(correction_id) not in cleanup_correction_ids
            ):
                cleanup_correction_ids.append(int(correction_id))

    owner = {
        "register_run": register_run,
        "register_raw_ids": register_raw_ids,
        "register_source_ids": register_source_ids,
        "register_correction_ids": register_correction_ids,
        "run_ids": lambda: tuple(cleanup_runs),
        "raw_ids": lambda: tuple(cleanup_raw_ids),
        "source_ids": lambda: tuple(cleanup_source_ids),
        "correction_ids": lambda: tuple(cleanup_correction_ids),
    }

    yield owner

    if (
        not cleanup_runs
        and not cleanup_raw_ids
        and not cleanup_source_ids
        and not cleanup_correction_ids
    ):
        return

    from src.database import engine

    with engine.begin() as connection:
        for correction_id in cleanup_correction_ids:
            connection.execute(
                text("""
                    DELETE FROM etl_test.ETLRejectCorrections
                    WHERE CorrectionID = :correction_id
                """),
                {"correction_id": correction_id},
            )

        # A fixture can create a reject under a second run while retaining a
        # RawRecordID from its owned source run. Remove corrections and rejects
        # by the registered raw IDs as well as by run ID, before deleting raw.
        for raw_id in cleanup_raw_ids:
            connection.execute(
                text("""
                    DELETE C
                    FROM etl_test.ETLRejectCorrections AS C
                    INNER JOIN etl_test.ETLRejectRecords AS R
                        ON R.RejectRecordID = C.RejectRecordID
                    WHERE R.RawRecordID = :raw_record_id
                """),
                {"raw_record_id": raw_id},
            )
            connection.execute(
                text("""
                    DELETE FROM etl_test.ETLRejectRecords
                    WHERE RawRecordID = :raw_record_id
                """),
                {"raw_record_id": raw_id},
            )

        for run_id in cleanup_runs:
            # Also catch a correction committed just before the fixture failed
            # to register its CorrectionID. The join limits cleanup to rejects
            # owned by this explicitly registered ETLRunID.
            connection.execute(
                text("""
                    DELETE C
                    FROM etl_test.ETLRejectCorrections AS C
                    INNER JOIN etl_test.ETLRejectRecords AS R
                        ON R.RejectRecordID = C.RejectRecordID
                    WHERE R.ETLRunID = :run_id
                """),
                {"run_id": run_id},
            )
            connection.execute(
                text("""
                    DELETE FROM dw_test.FactRetailTransactions
                    WHERE ETLRunID = :run_id
                """),
                {"run_id": run_id},
            )
            connection.execute(
                text("""
                    DELETE FROM etl_test.ETLRejectRecords
                    WHERE ETLRunID = :run_id
                """),
                {"run_id": run_id},
            )
            connection.execute(
                text("""
                    DELETE FROM etl_test.ETLDuplicateRecords
                    WHERE ETLRunID = :run_id
                """),
                {"run_id": run_id},
            )
            connection.execute(
                text("""
                    DELETE FROM etl_test.ETLBusinessExceptions
                    WHERE ETLRunID = :run_id
                """),
                {"run_id": run_id},
            )
            connection.execute(
                text("""
                    DELETE FROM etl_test.ETLDataQualityResults
                    WHERE ETLRunID = :run_id
                """),
                {"run_id": run_id},
            )
            connection.execute(
                text("""
                    DELETE FROM staging_test.RawRetailTransactions
                    WHERE ETLRunID = :run_id
                """),
                {"run_id": run_id},
            )
            # A source-file insert may commit before its returned identity is
            # registered. The run ID is already fixture-owned, so this catches
            # only source rows created under that exact synthetic run.
            connection.execute(
                text("""
                    DELETE FROM etl_test.ETLSourceFiles
                    WHERE ETLRunID = :run_id
                """),
                {"run_id": run_id},
            )
            for source_id in cleanup_source_ids:
                connection.execute(
                    text("""
                        DELETE FROM etl_test.ETLSourceFiles
                        WHERE SourceFileID = :source_id
                          AND ETLRunID = :run_id
                    """),
                    {
                        "source_id": source_id,
                        "run_id": run_id,
                    },
                )
        # Delete all logs after all reject rows have been removed. A source
        # reject can reference a different registered reprocessing run through
        # ReprocessedETLRunID (NO_ACTION FK).
        for run_id in cleanup_runs:
            connection.execute(
                text("""
                    DELETE FROM etl_test.ETLExecutionLog
                    WHERE ETLRunID = :run_id
                """),
                {"run_id": run_id},
            )


@pytest.fixture
def create_test_run():
    def create(run_id, pipeline_name="IntegrationSynthetic", on_created=None):
        from src.database import engine

        with engine.begin() as connection:
            connection.execute(
                text("""
                    INSERT INTO etl_test.ETLExecutionLog
                        (ETLRunID, PipelineName, RunStatus)
                    VALUES
                        (:run_id, :pipeline_name, 'RUNNING')
                """),
                {
                    "run_id": run_id,
                    "pipeline_name": pipeline_name,
                },
            )
            if on_created is not None:
                on_created(run_id)

    return create


@pytest.fixture
def create_test_source_file():
    def create(run_id, file_name, on_created=None):
        from src.database import engine

        file_hash = uuid.uuid4().hex
        with engine.begin() as connection:
            result = connection.execute(
                text("""
                    INSERT INTO etl_test.ETLSourceFiles
                    (
                        ETLRunID,
                        FileName,
                        FilePath,
                        FileHash,
                        FileFormat,
                        FileSizeBytes,
                        SourceSheetCount,
                        FileStatus,
                        IsTestFile
                    )
                    OUTPUT INSERTED.SourceFileID
                    VALUES
                    (
                        :run_id,
                        :file_name,
                        :file_path,
                        :file_hash,
                        'XLSX',
                        1,
                        1,
                        'LOADED',
                        1
                    )
                """),
                {
                    "run_id": run_id,
                    "file_name": file_name,
                    "file_path": f"/synthetic/{file_name}",
                    "file_hash": file_hash,
                },
            )
            source_file_id = result.scalar_one()
            if on_created is not None:
                on_created(source_file_id)
            return source_file_id

    return create


@pytest.fixture
def insert_test_staging_rows():
    def insert(run_id, source_file_id, rows):
        from src.database import engine

        raw_ids = []
        with engine.begin() as connection:
            for index, row in enumerate(rows, start=2):
                result = connection.execute(
                    text("""
                        INSERT INTO staging_test.RawRetailTransactions
                        (
                            SourceFileID,
                            ETLRunID,
                            SourceSheet,
                            SourceRowNumber,
                            InvoiceRaw,
                            StockCodeRaw,
                            DescriptionRaw,
                            QuantityRaw,
                            InvoiceDateRaw,
                            PriceRaw,
                            CustomerIDRaw,
                            CountryRaw
                        )
                        OUTPUT INSERTED.RawRecordID
                        VALUES
                        (
                            :source_file_id,
                            :run_id,
                            'SyntheticSheet',
                            :source_row,
                            :invoice,
                            :stock_code,
                            :description,
                            :quantity,
                            :invoice_date,
                            :price,
                            :customer_id,
                            :country
                        )
                    """),
                    {
                        "source_file_id": source_file_id,
                        "run_id": run_id,
                        "source_row": index,
                        "invoice": row["invoice"],
                        "stock_code": row["stock_code"],
                        "description": row["description"],
                        "quantity": row["quantity"],
                        "invoice_date": row["invoice_date"],
                        "price": row["price"],
                        "customer_id": row["customer_id"],
                        "country": row["country"],
                    },
                )
                raw_ids.append(result.scalar_one())
        return raw_ids

    return insert

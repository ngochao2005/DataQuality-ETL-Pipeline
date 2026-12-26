
import hashlib
import logging
from pathlib import Path


from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from src.database import engine
from src.config import PIPELINE_ENV, CONFIG


# ============================================================
# CONFIGURATION
# ============================================================

PROJECT_DIR = Path(__file__).resolve().parent.parent
SOURCE_DIR = PROJECT_DIR / "data" / "raw"

SUPPORTED_EXTENSIONS = {".xlsx"}
BATCH_SIZE = 10_000


STAGING_SCHEMA = (
    "staging_test" if PIPELINE_ENV == "TEST" else "staging"
)
ETL_SCHEMA = (
    "etl_test" if PIPELINE_ENV == "TEST" else "etl"
)

STAGING_TABLE = f"{STAGING_SCHEMA}.RawRetailTransactions"

ETL_SOURCE_FILES_TABLE = f"{ETL_SCHEMA}.ETLSourceFiles"

if CONFIG["staging_view"].split(".")[0] != STAGING_SCHEMA:
    raise RuntimeError("Environment schema configuration mismatch.")

if PIPELINE_ENV not in {"TEST", "PRODUCTION"}:
    raise RuntimeError(f"Unsupported environment: {PIPELINE_ENV}")

REQUIRED_COLUMNS = [
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country",
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)


# ============================================================
# SQL
# ============================================================

INSERT_SQL = text(f"""
    INSERT INTO {STAGING_TABLE} (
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
    VALUES (
        :source_file_id,
        :etl_run_id,
        :source_sheet,
        :source_row_number,
        :invoice,
        :stock_code,
        :description,
        :quantity,
        :invoice_date,
        :price,
        :customer_id,
        :country
    )
""")


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def discover_source_files():
    """Find supported source files in data/raw."""

    if not SOURCE_DIR.exists():
        logging.warning("Source directory does not exist: %s", SOURCE_DIR)
        return []

    source_files = sorted(
        path
        for path in SOURCE_DIR.iterdir()
        if path.is_file()
        and path.suffix.lower() in SUPPORTED_EXTENSIONS
        and not path.name.startswith("~$")
    )

    logging.info("Discovered %d source file(s).", len(source_files))

    for path in source_files:
        logging.info("Discovered source file: %s", path.name)

    return source_files


def calculate_file_hash(file_path: Path) -> str:
    """Calculate SHA-256 hash."""

    sha256 = hashlib.sha256()

    with file_path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            sha256.update(chunk)

    return sha256.hexdigest()


def convert_to_raw_string(value):
    """Convert Excel values to strings without business cleaning."""

    if value is None:
        return None

    if hasattr(value, "isoformat"):
        if hasattr(value, "hour"):
            return value.isoformat(sep=" ")
        return value.isoformat()

    return str(value)



def find_registered_source_file(connection, file_hash):
    """Find an existing file registration by SHA-256."""

    return connection.execute(
        text(f"""
            SELECT TOP (1)
                SourceFileID,
                ETLRunID,
                FileStatus
            FROM {ETL_SOURCE_FILES_TABLE}
            WHERE FileHash = :file_hash
        """),
        {"file_hash": file_hash},
    ).mappings().first()


def source_file_already_registered(file_hash):
    """Return True only when the file has already been loaded."""

    with engine.connect() as connection:
        existing = find_registered_source_file(
            connection,
            file_hash,
        )

    return (
        existing is not None
        and existing["FileStatus"] == "LOADED"
    )


def register_source_file(
    connection,
    etl_run_id,
    file_path: Path,
    file_hash,
    file_size,
    sheet_count,
):
    """Register a new file or reuse a failed registration."""

    existing = find_registered_source_file(
        connection,
        file_hash,
    )

    if existing is not None:
        if existing["FileStatus"] == "LOADED":
            raise ValueError("File has already been loaded.")

        source_file_id = existing["SourceFileID"]

        connection.execute(
            text(f"""
                UPDATE {ETL_SOURCE_FILES_TABLE}
                SET
                    ETLRunID = :etl_run_id,
                    FileName = :file_name,
                    FilePath = :file_path,
                    FileSizeBytes = :file_size,
                    SourceSheetCount = :sheet_count,
                    FileStatus = 'DISCOVERED'
                WHERE SourceFileID = :source_file_id
            """),
            {
                "source_file_id": source_file_id,
                "etl_run_id": etl_run_id,
                "file_name": file_path.name,
                "file_path": str(file_path),
                "file_size": file_size,
                "sheet_count": sheet_count,
            },
        )

        return source_file_id

    result = connection.execute(
        text(f"""
            INSERT INTO {ETL_SOURCE_FILES_TABLE} (
                ETLRunID,
                FileName,
                FilePath,
                FileHash,
                FileFormat,
                FileSizeBytes,
                SourceSheetCount,
                FileStatus
            )
            OUTPUT INSERTED.SourceFileID
            VALUES (
                :etl_run_id,
                :file_name,
                :file_path,
                :file_hash,
                'XLSX',
                :file_size,
                :sheet_count,
                'DISCOVERED'
            )
        """),
        {
            "etl_run_id": etl_run_id,
            "file_name": file_path.name,
            "file_path": str(file_path),
            "file_hash": file_hash,
            "file_size": file_size,
            "sheet_count": sheet_count,
        },
    )

    return result.scalar_one()



def validate_workbook(workbook):
    """Validate required columns in every worksheet."""

    header_maps = {}

    for sheet_name in workbook.sheetnames:
        worksheet = workbook[sheet_name]

        header_row = next(
            worksheet.iter_rows(
                min_row=1,
                max_row=1,
                values_only=True,
            ),
            None,
        )

        if not header_row:
            raise ValueError(f"Worksheet is empty: {sheet_name}")

        header_map = {
            str(value).strip(): index
            for index, value in enumerate(header_row)
            if value is not None
        }

        missing_columns = [
            column
            for column in REQUIRED_COLUMNS
            if column not in header_map
        ]

        if missing_columns:
            raise ValueError(
                f"Missing columns in sheet '{sheet_name}': "
                f"{missing_columns}"
            )

        header_maps[sheet_name] = header_map

    return header_maps


def get_cell_value(row, header_map, column_name):
    """Safely retrieve a cell value."""

    column_index = header_map[column_name]

    if column_index >= len(row):
        return None

    return convert_to_raw_string(row[column_index])


# ============================================================
# FAILURE REGISTRATION
# ============================================================


def record_failed_attempt(
    etl_run_id,
    file_path,
    file_hash,
    error,
    sheet_count=0,
):
    """
    Persist failed file metadata under the existing ETL Run.

    The main ingestion transaction is rolled back before this
    function is called. The Orchestrator owns ETL Run status.
    """

    with engine.begin() as connection:

        source_file_id = register_source_file(
            connection=connection,
            etl_run_id=etl_run_id,
            file_path=file_path,
            file_hash=file_hash,
            file_size=file_path.stat().st_size,
            sheet_count=sheet_count,
        )

        connection.execute(
            text(f"""
                UPDATE {ETL_SOURCE_FILES_TABLE}
                SET FileStatus = 'FAILED'
                WHERE SourceFileID = :source_file_id
            """),
            {"source_file_id": source_file_id},
        )

    return source_file_id

# ============================================================
# PROCESS ONE SOURCE FILE
# ============================================================


def process_source_file(
    file_path: Path,
    etl_run_id: str,
) -> dict:
    """
    Ingest one Excel file atomically under an existing ETL Run.

    The Orchestrator owns ETL Run creation and final status.
    """

    logging.info("=" * 70)
    logging.info("Environment: %s", PIPELINE_ENV)
    logging.info("Starting ingestion: %s", file_path.name)
    logging.info("ETL Run ID: %s", etl_run_id)

    result = {
        "file_name": file_path.name,
        "status": "FAILED",
        "source_count": 0,
        "loaded_count": 0,
        "source_file_id": None,
        "error_message": None,
    }

    if not file_path.exists():
        result["error_message"] = (
            f"Source file does not exist: {file_path}"
        )
        logging.error(result["error_message"])
        return result

    file_hash = calculate_file_hash(file_path)

    if source_file_already_registered(file_hash):
        logging.info(
            "Source file already loaded. Skipping: %s",
            file_path.name,
        )
        result["status"] = "SKIPPED"
        return result

    logging.info("SHA-256: %s", file_hash)

    workbook = None
    source_count = 0
    loaded_count = 0
    sheet_count = 0

    try:
        workbook = load_workbook(
            filename=file_path,
            read_only=True,
            data_only=True,
        )

        header_maps = validate_workbook(workbook)
        sheet_count = len(workbook.sheetnames)

        logging.info("Workbook sheets: %d", sheet_count)

        # One transaction per file.
        # All batches are committed together or rolled back together.
        with engine.begin() as connection:

            source_file_id = register_source_file(
                connection=connection,
                etl_run_id=etl_run_id,
                file_path=file_path,
                file_hash=file_hash,
                file_size=file_path.stat().st_size,
                sheet_count=sheet_count,
            )

            result["source_file_id"] = source_file_id

            logging.info("Source File ID: %s", source_file_id)

            for sheet_name in workbook.sheetnames:
                worksheet = workbook[sheet_name]
                header_map = header_maps[sheet_name]

                rows = worksheet.iter_rows(values_only=True)
                next(rows, None)

                batch = []

                logging.info("Processing worksheet: %s", sheet_name)

                for row_number, row in enumerate(rows, start=2):

                    if all(value is None for value in row):
                        continue

                    batch.append({
                        "source_file_id": source_file_id,
                        "etl_run_id": etl_run_id,
                        "source_sheet": sheet_name,
                        "source_row_number": row_number,
                        "invoice": get_cell_value(
                            row, header_map, "Invoice"
                        ),
                        "stock_code": get_cell_value(
                            row, header_map, "StockCode"
                        ),
                        "description": get_cell_value(
                            row, header_map, "Description"
                        ),
                        "quantity": get_cell_value(
                            row, header_map, "Quantity"
                        ),
                        "invoice_date": get_cell_value(
                            row, header_map, "InvoiceDate"
                        ),
                        "price": get_cell_value(
                            row, header_map, "Price"
                        ),
                        "customer_id": get_cell_value(
                            row, header_map, "Customer ID"
                        ),
                        "country": get_cell_value(
                            row, header_map, "Country"
                        ),
                    })

                    source_count += 1

                    if len(batch) >= BATCH_SIZE:
                        connection.execute(INSERT_SQL, batch)

                        loaded_count += len(batch)
                        batch.clear()

                        logging.info(
                            "Loaded %d records.",
                            loaded_count,
                        )

                if batch:
                    connection.execute(INSERT_SQL, batch)
                    loaded_count += len(batch)
                    batch.clear()

                logging.info("Completed worksheet: %s", sheet_name)

            connection.execute(
                text(f"""
                    UPDATE {ETL_SOURCE_FILES_TABLE}
                    SET FileStatus = 'LOADED'
                    WHERE SourceFileID = :source_file_id
                """),
                {"source_file_id": source_file_id},
            )

        # Transaction committed successfully.
        result["status"] = "SUCCESS"
        result["source_count"] = source_count
        result["loaded_count"] = loaded_count

        logging.info("Ingestion completed successfully.")
        logging.info("Source records: %d", source_count)
        logging.info("Loaded records: %d", loaded_count)

    except Exception as error:
        logging.exception("Ingestion failed: %s", file_path.name)

        result["error_message"] = str(error)[:4000]

        try:
            source_file_id = record_failed_attempt(
                etl_run_id=etl_run_id,
                file_path=file_path,
                file_hash=file_hash,
                error=error,
                sheet_count=sheet_count,
            )

            result["source_file_id"] = source_file_id

        except Exception:
            logging.exception("Could not persist failure metadata.")

    finally:
        if workbook is not None:
            workbook.close()

    return result

# ============================================================
# MAIN PIPELINE
# ============================================================


def main(etl_run_id: str):
    """
    Process all discovered source files under an existing ETL Run.

    ETL Run creation and final status are owned by the Orchestrator.
    """

    logging.info("=" * 70)
    logging.info("MULTI-FILE INGESTION")
    logging.info("Environment: %s", PIPELINE_ENV)
    logging.info("ETL Run ID: %s", etl_run_id)
    logging.info("Staging table: %s", STAGING_TABLE)
    logging.info("Source registry: %s", ETL_SOURCE_FILES_TABLE)
    logging.info("Source directory: %s", SOURCE_DIR)

    source_files = discover_source_files()

    results = {
        "SUCCESS": 0,
        "SKIPPED": 0,
        "FAILED": 0,
    }

    file_results = []

    for file_path in source_files:
        result = process_source_file(
            file_path=file_path,
            etl_run_id=etl_run_id,
        )

        status = result["status"]
        results[status] += 1
        file_results.append(result)

    summary = {
        "etl_run_id": etl_run_id,
        "environment": PIPELINE_ENV,
        "discovered": len(source_files),
        "successful": results["SUCCESS"],
        "skipped": results["SKIPPED"],
        "failed": results["FAILED"],
        "source_count": sum(
            item["source_count"] for item in file_results
        ),
        "loaded_count": sum(
            item["loaded_count"] for item in file_results
        ),
        "file_results": file_results,
    }

    logging.info("=" * 70)
    logging.info("MULTI-FILE INGESTION SUMMARY")
    logging.info("Discovered: %d", summary["discovered"])
    logging.info("Successful: %d", summary["successful"])
    logging.info("Skipped: %d", summary["skipped"])
    logging.info("Failed: %d", summary["failed"])
    logging.info("Source records: %d", summary["source_count"])
    logging.info("Loaded records: %d", summary["loaded_count"])

    return summary




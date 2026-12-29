
import hashlib
import uuid
from pathlib import Path

import pandas as pd
from sqlalchemy import text

try:
    from src.config import PIPELINE_ENV
except ImportError:
    from config import PIPELINE_ENV

try:
    from src.database import DB_NAME, engine
except ImportError:
    from database import DB_NAME, engine


PROJECT_DIR = Path(__file__).resolve().parent.parent
SOURCE_FILE = PROJECT_DIR / "data" / "test" / "incremental_test_v2.xlsx"

INSERT_SQL = text("""
    INSERT INTO staging_test.RawRetailTransactions (
        ETLRunID,
        SourceFileName,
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
        :ETLRunID,
        :SourceFileName,
        :SourceSheet,
        :SourceRowNumber,
        :InvoiceRaw,
        :StockCodeRaw,
        :DescriptionRaw,
        :QuantityRaw,
        :InvoiceDateRaw,
        :PriceRaw,
        :CustomerIDRaw,
        :CountryRaw
    )
""")


def normalize_value(value):
    if pd.isna(value):
        return None

    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d %H:%M:%S")

    return str(value).strip()


def calculate_file_hash(file_path):
    sha256 = hashlib.sha256()

    with open(file_path, "rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            sha256.update(chunk)

    return sha256.hexdigest()


def main():
    if PIPELINE_ENV != "TEST":
        raise RuntimeError(
            "Legacy test ingestion only supports TEST. "
            "Set PIPELINE_ENV=TEST before execution."
        )

    if DB_NAME != "DataQualityDB":
        raise RuntimeError(
            "Legacy test ingestion requires DB_NAME=DataQualityDB."
        )

    print("=" * 65)
    print("TEST DATA INGESTION")
    print("=" * 65)

    if not SOURCE_FILE.exists():
        raise FileNotFoundError(
            f"Test file not found: {SOURCE_FILE}"
        )

    file_hash = calculate_file_hash(SOURCE_FILE)
    file_name = SOURCE_FILE.name

    print(f"Source file: {file_name}")
    print(f"SHA-256: {file_hash}")

    # Đọc tất cả các sheet trong workbook
    sheets = pd.read_excel(
        SOURCE_FILE,
        sheet_name=None,
        dtype=object
    )

    records = []

    required_columns = [
        "Invoice",
        "StockCode",
        "Description",
        "Quantity",
        "InvoiceDate",
        "Price",
        "Customer ID",
        "Country",
    ]

    for sheet_name, df in sheets.items():
        missing_columns = [
            col for col in required_columns
            if col not in df.columns
        ]

        if missing_columns:
            raise ValueError(
                f"Sheet '{sheet_name}' missing columns: "
                f"{missing_columns}"
            )

        for row_number, row in enumerate(
            df.to_dict(orient="records"), start=2
        ):
            records.append({
                "SourceSheet": str(sheet_name),
                "SourceRowNumber": row_number,
                "InvoiceRaw": normalize_value(row["Invoice"]),
                "StockCodeRaw": normalize_value(row["StockCode"]),
                "DescriptionRaw": normalize_value(row["Description"]),
                "QuantityRaw": normalize_value(row["Quantity"]),
                "InvoiceDateRaw": normalize_value(row["InvoiceDate"]),
                "PriceRaw": normalize_value(row["Price"]),
                "CustomerIDRaw": normalize_value(row["Customer ID"]),
                "CountryRaw": normalize_value(row["Country"]),
            })

    if not records:
        raise ValueError("No records found in test workbook.")

    print(f"Records discovered: {len(records)}")

    # Dùng hash file làm khóa nhận diện để tránh nạp lại
    # cùng một file.
    with engine.begin() as connection:
        existing = connection.execute(
            text("""
                SELECT COUNT(*)
                FROM staging_test.RawRetailTransactions
                WHERE SourceFileName = :file_name
            """),
            {"file_name": file_name}
        ).scalar_one()

        if existing > 0:
            print(
                "This test file has already been loaded. "
                "Skipping ingestion."
            )
            return

        etl_run_id = str(uuid.uuid4())

        payload = [
            {
                "ETLRunID": etl_run_id,
                "SourceFileName": file_name,
                **record,
            }
            for record in records
        ]

        connection.execute(INSERT_SQL, payload)

    print(f"ETLRunID: {etl_run_id}")
    print(f"Inserted records: {len(records)}")
    print("TEST DATA INGESTION SUCCESS")


if __name__ == "__main__":
    main()

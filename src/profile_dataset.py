
from pathlib import Path
import pandas as pd

FILE_PATH = Path("data/raw/online_retail_II.xlsx")
REPORT_DIR = Path("reports")

EXPECTED_COLUMNS = [
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country"
]


def load_dataset():
    """Read and combine all sheets from Excel."""

    if not FILE_PATH.exists():
        raise FileNotFoundError(FILE_PATH)

    excel = pd.ExcelFile(FILE_PATH)
    dataframes = []

    for sheet in excel.sheet_names:
        df = pd.read_excel(
            FILE_PATH,
            sheet_name=sheet
        )

        if list(df.columns) != EXPECTED_COLUMNS:
            raise ValueError(
                f"Unexpected columns in sheet: {sheet}"
            )

        df["SourceSheet"] = sheet
        dataframes.append(df)

    combined = pd.concat(
        dataframes,
        ignore_index=True
    )

    return combined


def profile_dataset(df):
    """Generate data quality profiling reports."""

    REPORT_DIR.mkdir(exist_ok=True)

    print("\n===== DATASET OVERVIEW =====")
    print("Total rows:", len(df))
    print("Total columns:", len(df.columns))

    # 1. Missing values
    missing_report = pd.DataFrame({
        "missing_count": df.isnull().sum(),
        "missing_percentage": (
            df.isnull().mean() * 100
        ).round(2)
    })

    print("\n===== MISSING VALUES =====")
    print(missing_report)

    # 2. Duplicate records
    duplicate_count = df.duplicated(
        subset=EXPECTED_COLUMNS
    ).sum()

    print("\n===== DUPLICATES =====")
    print("Full-row duplicates:", duplicate_count)

    # 3. Quantity analysis
    negative_quantity = (
        df["Quantity"] < 0
    ).sum()

    zero_quantity = (
        df["Quantity"] == 0
    ).sum()

    # 4. Price analysis
    zero_price = (
        df["Price"] == 0
    ).sum()

    negative_price = (
        df["Price"] < 0
    ).sum()

    # 5. Cancellation invoices
    cancellation = (
        df["Invoice"]
        .astype("string")
        .str.strip()
        .str.upper()
        .str.startswith("C", na=False)
    )

    # 6. Customer ID analysis
    missing_customer = (
        df["Customer ID"].isna()
    ).sum()

    # 7. Source sheet statistics
    source_report = (
        df.groupby("SourceSheet")
        .size()
        .reset_index(name="record_count")
    )

    # 8. Data quality summary
    quality_summary = pd.DataFrame([
        ["Total records", len(df)],
        ["Full-row duplicates", int(duplicate_count)],
        ["Missing Customer ID", int(missing_customer)],
        ["Negative Quantity", int(negative_quantity)],
        ["Zero Quantity", int(zero_quantity)],
        ["Zero Price", int(zero_price)],
        ["Negative Price", int(negative_price)],
        ["Cancellation invoices", int(cancellation.sum())]
    ], columns=["Metric", "Value"])

    print("\n===== BUSINESS PROFILING =====")
    print(quality_summary.to_string(index=False))

    print("\n===== SOURCE DISTRIBUTION =====")
    print(source_report.to_string(index=False))

    # 9. Export reports
    missing_report.to_csv(
        REPORT_DIR / "missing_values.csv",
        encoding="utf-8-sig"
    )

    quality_summary.to_csv(
        REPORT_DIR / "quality_summary.csv",
        index=False,
        encoding="utf-8-sig"
    )

    source_report.to_csv(
        REPORT_DIR / "source_distribution.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\nReports exported successfully!")


def main():
    print("Loading dataset...")

    df = load_dataset()

    print("Dataset loaded successfully!")

    profile_dataset(df)


if __name__ == "__main__":
    main()

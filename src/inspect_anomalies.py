
from pathlib import Path
import pandas as pd

FILE_PATH = Path("data/raw/online_retail_II.xlsx")
REPORT_DIR = Path("reports")

KEY_COLUMNS = [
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
    excel = pd.ExcelFile(FILE_PATH)
    frames = []

    for sheet in excel.sheet_names:
        df = pd.read_excel(
            FILE_PATH,
            sheet_name=sheet
        )
        df["SourceSheet"] = sheet
        frames.append(df)

    return pd.concat(
        frames,
        ignore_index=True
    )


def inspect_anomalies(df):
    REPORT_DIR.mkdir(exist_ok=True)

    # 1. Duplicate analysis
    duplicate_mask = df.duplicated(
        subset=KEY_COLUMNS,
        keep="first"
    )

    duplicate_rows = df[duplicate_mask]

    print("\n===== DUPLICATE ANALYSIS =====")
    print("Duplicate excess rows:", len(duplicate_rows))

    duplicate_groups = (
        df.groupby(KEY_COLUMNS, dropna=False)
        .size()
        .reset_index(name="Occurrences")
    )

    duplicate_groups = duplicate_groups[
        duplicate_groups["Occurrences"] > 1
    ]

    print(
        "Duplicate groups:",
        len(duplicate_groups)
    )

    # 2. Cancellation analysis
    cancellation_mask = (
        df["Invoice"]
        .astype("string")
        .str.strip()
        .str.upper()
        .str.startswith("C", na=False)
    )

    cancellation = df[cancellation_mask]

    print("\n===== CANCELLATION ANALYSIS =====")
    print("Cancellation records:", len(cancellation))
    print(
        "Distinct cancellation invoices:",
        cancellation["Invoice"].nunique()
    )

    # 3. Negative quantity
    negative_quantity = df[
        df["Quantity"] < 0
    ]

    print("\n===== NEGATIVE QUANTITY =====")
    print("Records:", len(negative_quantity))

    # 4. Zero price
    zero_price = df[
        df["Price"] == 0
    ]

    print("\n===== ZERO PRICE =====")
    print("Records:", len(zero_price))

    # 5. Negative price
    negative_price = df[
        df["Price"] < 0
    ]

    print("\n===== NEGATIVE PRICE =====")
    print("Records:", len(negative_price))

    # 6. Missing customer
    missing_customer = df[
        df["Customer ID"].isna()
    ]

    print("\n===== MISSING CUSTOMER =====")
    print("Records:", len(missing_customer))

    # Export sample records for inspection
    duplicate_rows.head(1000).to_csv(
        REPORT_DIR / "duplicate_samples.csv",
        index=False,
        encoding="utf-8-sig"
    )

    cancellation.head(1000).to_csv(
        REPORT_DIR / "cancellation_samples.csv",
        index=False,
        encoding="utf-8-sig"
    )

    negative_quantity.head(1000).to_csv(
        REPORT_DIR / "negative_quantity_samples.csv",
        index=False,
        encoding="utf-8-sig"
    )

    zero_price.head(1000).to_csv(
        REPORT_DIR / "zero_price_samples.csv",
        index=False,
        encoding="utf-8-sig"
    )

    negative_price.to_csv(
        REPORT_DIR / "negative_price_samples.csv",
        index=False,
        encoding="utf-8-sig"
    )

    missing_customer.head(1000).to_csv(
        REPORT_DIR / "missing_customer_samples.csv",
        index=False,
        encoding="utf-8-sig"
    )

    duplicate_groups.head(1000).to_csv(
        REPORT_DIR / "duplicate_groups.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\nAll anomaly reports exported!")


def main():
    print("Loading dataset...")
    df = load_dataset()

    print("Dataset loaded:", df.shape)

    inspect_anomalies(df)


if __name__ == "__main__":
    main()

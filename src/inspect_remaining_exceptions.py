
from pathlib import Path
import pandas as pd

FILE_PATH = Path("data/raw/online_retail_II.xlsx")
REPORT_DIR = Path("reports")

def load_dataset():
    excel = pd.ExcelFile(FILE_PATH)
    frames = []

    for sheet in excel.sheet_names:
        df = pd.read_excel(FILE_PATH, sheet_name=sheet)
        df["SourceSheet"] = sheet
        frames.append(df)

    return pd.concat(frames, ignore_index=True)


def main():
    print("Loading dataset...")
    df = load_dataset()

    REPORT_DIR.mkdir(exist_ok=True)

    # 1. Negative Quantity without cancellation invoice
    invoice = (
        df["Invoice"].astype("string")
        .str.strip().str.upper()
    )

    non_cancellation_negative = df[
        (df["Quantity"] < 0)
        & (~invoice.str.startswith("C", na=False))
    ].copy()

    print("\n===== NON-CANCELLATION NEGATIVE QUANTITY =====")
    print("Total records:", len(non_cancellation_negative))

    print("\nTop descriptions:")
    print(
        non_cancellation_negative["Description"]
        .value_counts(dropna=False)
        .head(20)
    )

    print("\nTop invoices:")
    print(
        non_cancellation_negative["Invoice"]
        .value_counts()
        .head(20)
    )

    non_cancellation_negative.to_csv(
        REPORT_DIR / "non_cancellation_negative_quantity.csv",
        index=False,
        encoding="utf-8-sig"
    )

    # 2. Zero Price with other descriptions
    zero_price = df[df["Price"] == 0].copy()

    descriptions = zero_price["Description"].astype("string").str.lower()

    keywords = (
        "damage|lost|missing|short|discolour|"
        "no stock|mixed|manual|test"
    )

    keyword_mask = descriptions.str.contains(
        keywords, na=False, regex=True
    )

    other_zero_price = zero_price[
        zero_price["Description"].notna() & (~keyword_mask)
    ].copy()

    print("\n===== OTHER ZERO PRICE DESCRIPTIONS =====")
    print("Total records:", len(other_zero_price))

    print("\nTop descriptions:")
    print(
        other_zero_price["Description"]
        .value_counts()
        .head(30)
    )

    other_zero_price.to_csv(
        REPORT_DIR / "other_zero_price_descriptions.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\nReports exported successfully!")


if __name__ == "__main__":
    main()

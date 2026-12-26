
from pathlib import Path
import pandas as pd

FILE_PATH = Path("data/raw/online_retail_II.xlsx")

KEY_COLUMNS = [
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country",
]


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

    invoice = df["Invoice"].astype("string").str.strip().str.upper()
    is_cancellation = invoice.str.startswith("C", na=False)

    # 1. Negative quantity analysis
    negative_qty = df[df["Quantity"] < 0].copy()
    negative_invoice = (
        negative_qty["Invoice"]
        .astype("string")
        .str.strip()
        .str.upper()
        .str.startswith("C", na=False)
    )

    print("\n===== NEGATIVE QUANTITY ANALYSIS =====")
    print("Total:", len(negative_qty))
    print("Invoice starts with C:", int(negative_invoice.sum()))
    print("Invoice does not start with C:", int((~negative_invoice).sum()))

    # 2. Zero price analysis
    zero_price = df[df["Price"] == 0].copy()
    descriptions = zero_price["Description"].astype("string").str.lower()

    keywords = (
        "damage|lost|missing|short|discolour|"
        "no stock|mixed|manual|test"
    )
    operational_description = descriptions.str.contains(
        keywords, na=False, regex=True
    )

    print("\n===== ZERO PRICE ANALYSIS =====")
    print("Total:", len(zero_price))
    print("Missing Description:", int(zero_price["Description"].isna().sum()))
    print("Description matching operational keywords:",
          int(operational_description.sum()))
    print("Other descriptions:",
          int((~zero_price["Description"].isna() & ~operational_description).sum()))

    # 3. Duplicate analysis across both sheets
    duplicate_groups = (
        df.groupby(KEY_COLUMNS, dropna=False)
        .agg(
            Occurrences=("Invoice", "size"),
            SourceSheetCount=("SourceSheet", "nunique")
        )
        .reset_index()
    )

    duplicate_groups = duplicate_groups[
        duplicate_groups["Occurrences"] > 1
    ]

    cross_sheet = duplicate_groups[
        duplicate_groups["SourceSheetCount"] > 1
    ]

    print("\n===== DUPLICATE ANALYSIS =====")
    print("Duplicate groups:", len(duplicate_groups))
    print("Groups appearing in both sheets:", len(cross_sheet))
    print("Rows involved in duplicate groups:",
          int(duplicate_groups["Occurrences"].sum()))

    # 4. Save complete duplicate group report
    Path("reports").mkdir(exist_ok=True)

    duplicate_groups.to_csv(
        "reports/duplicate_groups_full.csv",
        index=False,
        encoding="utf-8-sig"
    )

    cross_sheet.to_csv(
        "reports/cross_sheet_duplicates.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\nReports exported successfully!")


if __name__ == "__main__":
    main()

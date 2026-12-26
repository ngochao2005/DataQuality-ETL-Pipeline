
from pathlib import Path
import pandas as pd

FILE_PATH = Path("data/raw/online_retail_II.xlsx")


def main():
    if not FILE_PATH.exists():
        raise FileNotFoundError(
            f"Cannot find dataset: {FILE_PATH}"
        )

    # 1. Inspect Excel sheets
    excel_file = pd.ExcelFile(FILE_PATH)

    print("===== EXCEL SHEETS =====")
    print(excel_file.sheet_names)

    # 2. Read each sheet
    for sheet in excel_file.sheet_names:
        print(f"\n===== SHEET: {sheet} =====")

        df = pd.read_excel(
            FILE_PATH,
            sheet_name=sheet
        )

        print("Shape:", df.shape)

        print("\nColumns:")
        print(df.columns.tolist())

        print("\nData types:")
        print(df.dtypes)

        print("\nFirst 5 rows:")
        print(df.head().to_string())

        print("\nMissing values:")
        print(df.isnull().sum())

        print("\nDuplicate records:")
        print(df.duplicated().sum())


if __name__ == "__main__":
    main()

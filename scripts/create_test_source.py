from pathlib import Path

from openpyxl import Workbook


PROJECT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_FILE = PROJECT_DIR / "data" / "test" / "incremental_test.xlsx"

HEADERS = [
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country",
]

TEST_DATA = [
    ["TEST10001", "TEST001", "Test Product A", 2, "2026-01-01 10:00:00", 10.5, 10001, "United Kingdom"],
    ["TEST10002", "TEST002", "Test Product B", 3, "2026-01-02 11:00:00", 20.0, 10002, "Germany"],
    ["TEST10003", "TEST003", "Test Product C", 1, "2026-01-03 12:00:00", 15.0, 10003, "France"],
    ["TEST10004", "TEST004", "Test Product D", 5, "2026-01-04 13:00:00", 8.0, 10004, "Spain"],
    ["TEST10005", "TEST005", "Test Product E", 4, "2026-01-05 14:00:00", 12.0, 10005, "Italy"],
]


def main():
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "TestData"

    worksheet.append(HEADERS)

    for row in TEST_DATA:
        worksheet.append(row)

    workbook.save(OUTPUT_FILE)
    workbook.close()

    print(f"Test file created: {OUTPUT_FILE}")
    print(f"Test records: {len(TEST_DATA)}")


if __name__ == "__main__":
    main()

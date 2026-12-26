import pandas as pd
from pathlib import Path

output = Path("data/test/incremental_test_v2.xlsx")

data = [
    {
        "Invoice": "TEST10006",
        "StockCode": "10002",
        "Description": "INFLATABLE POLITICAL GLOBE",
        "Quantity": 2,
        "InvoiceDate": "2026-01-06 10:00:00",
        "Price": 10.5,
        "Customer ID": 10006,
        "Country": "United Kingdom"
    },
    {
        "Invoice": "489434",
        "StockCode": "85048",
        "Description": "15CM CHRISTMAS GLASS BALL 20 LIGHTS",
        "Quantity": 12,
        "InvoiceDate": "2009-12-01 07:45:00",
        "Price": 6.95,
        "Customer ID": 13085,
        "Country": "United Kingdom"
    }
]

df = pd.DataFrame(data)
df.to_excel(output, index=False, sheet_name="TestData")

print(f"Created: {output}")
print(df.to_string(index=False))
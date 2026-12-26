
import os
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

DB_SERVER = os.getenv("DB_SERVER")
DB_NAME = os.getenv("DB_NAME")
DB_DRIVER = os.getenv("DB_DRIVER")
TRUSTED_CONNECTION = os.getenv(
    "DB_TRUSTED_CONNECTION", "yes"
)
TRUST_SERVER_CERTIFICATE = os.getenv(
    "DB_TRUST_SERVER_CERTIFICATE", "yes"
)

class _UnavailableDatabaseEngine:
    def begin(self):
        raise RuntimeError(
            "Database configuration is incomplete. "
            "Set DB_SERVER, DB_NAME, and DB_DRIVER."
        )

    def connect(self):
        raise RuntimeError(
            "Database configuration is incomplete. "
            "Set DB_SERVER, DB_NAME, and DB_DRIVER."
        )


engine = _UnavailableDatabaseEngine()

if DB_SERVER and DB_NAME and DB_DRIVER:
    connection_string = (
        f"DRIVER={{{DB_DRIVER}}};"
        f"SERVER={DB_SERVER};"
        f"DATABASE={DB_NAME};"
        f"Trusted_Connection={TRUSTED_CONNECTION};"
        f"TrustServerCertificate={TRUST_SERVER_CERTIFICATE};"
    )

    connection_url = (
        "mssql+pyodbc:///?odbc_connect="
        + quote_plus(connection_string)
    )

    engine = create_engine(
        connection_url,
        fast_executemany=True,
        pool_pre_ping=True
    )


def test_connection():
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT DB_NAME()")
        )
        print("Connected database:", result.scalar())


if __name__ == "__main__":
    test_connection()

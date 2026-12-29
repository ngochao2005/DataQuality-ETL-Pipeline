
import os

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine, event, text

load_dotenv()

DB_SERVER = os.getenv("DB_SERVER")
DB_NAME = os.getenv("DB_NAME")
DB_DRIVER = os.getenv("DB_DRIVER")
DB_AUTH_MODE = os.getenv("DB_AUTH_MODE", "windows").strip().lower()
DB_USERNAME = os.getenv("DB_USERNAME")
DB_PASSWORD = os.getenv("DB_PASSWORD")
TRUSTED_CONNECTION = os.getenv("DB_TRUSTED_CONNECTION", "yes").strip().lower()
TRUST_SERVER_CERTIFICATE = os.getenv(
    "DB_TRUST_SERVER_CERTIFICATE", "yes"
).strip().lower()

EXPECTED_DATABASE_NAME = "DataQualityDB"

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

def validate_database_configuration() -> None:
    validate_authentication_configuration()

    if not DB_NAME:
        raise RuntimeError(
            "DB_NAME is required. Expected DataQualityDB."
        )
    if DB_NAME != EXPECTED_DATABASE_NAME:
        raise RuntimeError(
            f"Database configuration rejected: "
            f"DB_NAME must be {EXPECTED_DATABASE_NAME}."
        )
    if not DB_SERVER:
        raise RuntimeError("DB_SERVER is required.")
    if not DB_DRIVER:
        raise RuntimeError("DB_DRIVER is required.")


def validate_authentication_configuration() -> None:
    """Validate explicit authentication settings without exposing secrets."""

    if DB_AUTH_MODE not in {"windows", "sql"}:
        raise RuntimeError(
            "DB_AUTH_MODE must be either 'windows' or 'sql'."
        )

    if TRUST_SERVER_CERTIFICATE not in {"yes", "no"}:
        raise RuntimeError(
            "DB_TRUST_SERVER_CERTIFICATE must be either 'yes' or 'no'."
        )

    if DB_AUTH_MODE == "windows":
        if TRUSTED_CONNECTION != "yes":
            raise RuntimeError(
                "Windows authentication requires DB_TRUSTED_CONNECTION=yes."
            )
        if DB_USERNAME or DB_PASSWORD:
            raise RuntimeError(
                "DB_USERNAME and DB_PASSWORD must be unset when "
                "DB_AUTH_MODE=windows."
            )
        return

    if not DB_USERNAME or not DB_USERNAME.strip():
        raise RuntimeError(
            "DB_USERNAME is required when DB_AUTH_MODE=sql."
        )
    if DB_PASSWORD is None or DB_PASSWORD == "":
        raise RuntimeError(
            "DB_PASSWORD is required when DB_AUTH_MODE=sql."
        )

    if os.getenv("PIPELINE_ENV", "").strip().upper() != "TEST":
        raise RuntimeError(
            "SQL authentication is restricted to PIPELINE_ENV=TEST."
        )


def _build_database_url() -> URL:
    """Build a structured SQLAlchemy URL; SQL credentials stay in fields."""

    validate_database_configuration()

    query = {
        "driver": DB_DRIVER,
        "TrustServerCertificate": TRUST_SERVER_CERTIFICATE,
    }

    if DB_AUTH_MODE == "windows":
        return URL.create(
            "mssql+pyodbc",
            host=DB_SERVER,
            database=DB_NAME,
            query=query,
        )

    query["Trusted_Connection"] = "no"
    return URL.create(
        "mssql+pyodbc",
        username=DB_USERNAME.strip(),
        password=DB_PASSWORD,
        host=DB_SERVER,
        database=DB_NAME,
        query=query,
    )


def validate_physical_database(dbapi_connection) -> None:
    """Reject a physical connection that is not DataQualityDB."""

    try:
        cursor = dbapi_connection.cursor()
    except Exception as exc:
        raise RuntimeError(
            "Could not determine the SQL Server physical database name."
        ) from exc

    query_error = None
    close_error = None
    row = None

    try:
        cursor.execute("SELECT DB_NAME()")
        row = cursor.fetchone()
    except Exception as exc:
        query_error = RuntimeError(
            "Could not determine the SQL Server physical database name."
        )
        query_error.__cause__ = exc
    finally:
        try:
            cursor.close()
        except Exception as exc:
            close_error = exc

    if query_error is not None:
        raise query_error

    if not row:
        raise RuntimeError(
            "Could not determine the SQL Server physical database name."
        )

    try:
        actual_database_value = row[0]
    except (IndexError, TypeError) as exc:
        raise RuntimeError(
            "Could not determine the SQL Server physical database name."
        ) from exc

    if not isinstance(actual_database_value, str):
        raise RuntimeError(
            "Could not determine the SQL Server physical database name."
        )

    actual_database = actual_database_value.strip()

    if not actual_database:
        raise RuntimeError(
            "Could not determine the SQL Server physical database name."
        )

    if actual_database != EXPECTED_DATABASE_NAME:
        raise RuntimeError(
            "SQL Server physical database identity rejected: "
            f"expected {EXPECTED_DATABASE_NAME}, got {actual_database}."
        )

    if close_error is not None:
        raise RuntimeError(
            "Could not verify the SQL Server physical database name "
            "because the verification cursor could not be closed."
        ) from close_error


def install_database_identity_guard(sqlalchemy_engine) -> None:
    event.listen(
        sqlalchemy_engine,
        "connect",
        lambda dbapi_connection, _record: validate_physical_database(
            dbapi_connection
        ),
    )


def create_database_engine():
    engine = create_engine(
        _build_database_url(),
        fast_executemany=True,
        pool_pre_ping=True
    )
    install_database_identity_guard(engine)
    return engine


validate_authentication_configuration()

if DB_SERVER and DB_NAME and DB_DRIVER:
    engine = create_database_engine()


def test_connection():
    validate_database_configuration()
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT DB_NAME()")
        )
        print("Connected database:", result.scalar())


if __name__ == "__main__":
    test_connection()

import os

import pytest
from sqlalchemy import text


@pytest.fixture(autouse=True)
def require_test_database_principal():
    """Refuse every integration test unless connected as a non-dbo TEST user."""

    if os.getenv("RUN_INTEGRATION_TESTS") != "1":
        return

    if os.getenv("PIPELINE_ENV", "").strip().upper() != "TEST":
        pytest.fail("Integration tests require PIPELINE_ENV=TEST.")
    if os.getenv("ALLOW_PRODUCTION", "NO").strip().upper() == "YES":
        pytest.fail("Integration tests refuse ALLOW_PRODUCTION=YES.")

    from src.database import engine

    with engine.connect() as connection:
        identity = connection.execute(
            text("SELECT DB_NAME() AS DatabaseName, USER_NAME() AS DatabaseUser")
        ).mappings().one()

    if identity["DatabaseName"] != "DataQualityDB":
        pytest.fail("Integration connection is not attached to DataQualityDB.")
    if str(identity["DatabaseUser"]).strip().casefold() == "dbo":
        pytest.fail("Integration tests must use a dedicated TEST principal, not dbo.")


import os

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_INTEGRATION_TESTS") != "1",
    reason="Integration tests are disabled.",
)


def test_database_connection_and_test_schema():
    assert os.getenv("PIPELINE_ENV") == "TEST", (
        "Integration tests must run with PIPELINE_ENV=TEST"
    )
    assert os.getenv("ALLOW_PRODUCTION", "NO").upper() != "YES", (
        "Production execution is not allowed for integration tests."
    )

    from src.database import engine

    with engine.connect() as connection:
        database_name = connection.execute(
            text("SELECT DB_NAME()")
        ).scalar_one()

        test_schemas = connection.execute(
            text("""
                SELECT name
                FROM sys.schemas
                WHERE name IN (
                    'staging_test',
                    'dw_test',
                    'etl_test'
                )
            """)
        ).scalars().all()

    assert database_name == "DataQualityDB"
    assert set(test_schemas) == {
        "staging_test",
        "dw_test",
        "etl_test",
    }

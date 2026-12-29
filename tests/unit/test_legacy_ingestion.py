import pytest

import src.ingest_test_data as legacy_ingestion


def test_legacy_ingestion_rejects_missing_or_production_environment(monkeypatch):
    monkeypatch.setattr(
        legacy_ingestion,
        "PIPELINE_ENV",
        "PRODUCTION",
    )
    monkeypatch.setattr(
        legacy_ingestion,
        "DB_NAME",
        "DataQualityDB",
    )

    with pytest.raises(RuntimeError, match="only supports TEST"):
        legacy_ingestion.main()


def test_legacy_ingestion_rejects_wrong_database(monkeypatch):
    monkeypatch.setattr(
        legacy_ingestion,
        "PIPELINE_ENV",
        "TEST",
    )
    monkeypatch.setattr(
        legacy_ingestion,
        "DB_NAME",
        "OTHER_DATABASE",
    )

    with pytest.raises(RuntimeError, match="DB_NAME=DataQualityDB"):
        legacy_ingestion.main()

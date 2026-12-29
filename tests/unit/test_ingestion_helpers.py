import hashlib
from datetime import datetime, date
from pathlib import Path
from unittest.mock import Mock

import pytest
from openpyxl import Workbook

from src import ingest_to_staging
from src.ingest_to_staging import (
    REQUIRED_COLUMNS,
    calculate_file_hash,
    convert_to_raw_string,
    discover_source_files,
    get_cell_value,
    validate_workbook,
    source_dir_for_environment,
    _require_running_etl_run,
)


# ============================================================
# convert_to_raw_string
# ============================================================

def test_convert_none_to_none():
    assert convert_to_raw_string(None) is None


def test_convert_integer_to_string():
    assert convert_to_raw_string(100) == "100"


def test_convert_float_to_string():
    assert convert_to_raw_string(10.5) == "10.5"


def test_convert_datetime_to_string():
    value = datetime(2026, 12, 26, 10, 30, 15)

    assert convert_to_raw_string(value) == "2026-12-26 10:30:15"


def test_convert_date_to_string():
    value = date(2026, 12, 26)

    assert convert_to_raw_string(value) == "2026-12-26"


# ============================================================
# calculate_file_hash
# ============================================================

def test_calculate_file_hash(tmp_path):
    file_path = tmp_path / "sample.txt"
    content = b"Data Engineering Pipeline"

    file_path.write_bytes(content)

    expected_hash = hashlib.sha256(content).hexdigest()

    assert calculate_file_hash(file_path) == expected_hash


def test_same_content_has_same_hash(tmp_path):
    file_1 = tmp_path / "file_1.txt"
    file_2 = tmp_path / "file_2.txt"

    file_1.write_bytes(b"same content")
    file_2.write_bytes(b"same content")

    assert calculate_file_hash(file_1) == calculate_file_hash(file_2)


def test_different_content_has_different_hash(tmp_path):
    file_1 = tmp_path / "file_1.txt"
    file_2 = tmp_path / "file_2.txt"

    file_1.write_bytes(b"content A")
    file_2.write_bytes(b"content B")

    assert calculate_file_hash(file_1) != calculate_file_hash(file_2)


# ============================================================
# validate_workbook
# ============================================================

def create_valid_workbook():
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Year 2009-2010"

    worksheet.append(REQUIRED_COLUMNS)

    return workbook


def test_validate_workbook_with_valid_headers():
    workbook = create_valid_workbook()

    result = validate_workbook(workbook)

    assert "Year 2009-2010" in result

    header_map = result["Year 2009-2010"]

    for column in REQUIRED_COLUMNS:
        assert column in header_map


def test_validate_workbook_with_missing_column():
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "InvalidSheet"

    invalid_headers = REQUIRED_COLUMNS[:-1]
    worksheet.append(invalid_headers)

    with pytest.raises(ValueError, match="Missing columns"):
        validate_workbook(workbook)


def test_validate_workbook_rejects_duplicate_required_column():
    workbook = create_valid_workbook()
    worksheet = workbook["Year 2009-2010"]
    worksheet.cell(row=1, column=len(REQUIRED_COLUMNS) + 1).value = "Invoice"

    with pytest.raises(ValueError, match="Duplicate required columns.*Invoice"):
        validate_workbook(workbook)


def test_validate_workbook_with_multiple_sheets():
    workbook = create_valid_workbook()

    second_sheet = workbook.create_sheet("Year 2010-2011")
    second_sheet.append(REQUIRED_COLUMNS)

    result = validate_workbook(workbook)

    assert len(result) == 2
    assert "Year 2009-2010" in result
    assert "Year 2010-2011" in result


# ============================================================
# get_cell_value
# ============================================================

def test_get_cell_value_returns_correct_value():
    row = ("489434", "85048", "PRODUCT", "12")
    header_map = {
        "Invoice": 0,
        "StockCode": 1,
        "Description": 2,
        "Quantity": 3,
    }

    result = get_cell_value(row, header_map, "StockCode")

    assert result == "85048"


def test_get_cell_value_returns_none_when_index_out_of_range():
    row = ("489434",)
    header_map = {"Quantity": 3}

    result = get_cell_value(row, header_map, "Quantity")

    assert result is None


# ============================================================
# discover_source_files
# ============================================================

def test_discover_source_files_only_returns_supported_files(
    tmp_path,
    monkeypatch,
):
    (tmp_path / "retail_1.xlsx").touch()
    (tmp_path / "retail_2.XLSX").touch()
    (tmp_path / "notes.txt").touch()
    (tmp_path / "~$temporary.xlsx").touch()

    monkeypatch.setattr(
        "src.ingest_to_staging.SOURCE_DIR",
        tmp_path,
    )
    monkeypatch.delenv("TEST_SOURCE_FILES", raising=False)

    result = discover_source_files()

    file_names = [path.name for path in result]

    assert file_names == ["retail_1.xlsx", "retail_2.XLSX"]


def test_discover_source_files_when_directory_does_not_exist(
    tmp_path,
    monkeypatch,
):
    missing_directory = tmp_path / "missing"

    monkeypatch.setattr(
        "src.ingest_to_staging.SOURCE_DIR",
        missing_directory,
    )

    assert discover_source_files() == []


def test_source_directory_follows_pipeline_environment(tmp_path, monkeypatch):
    monkeypatch.setattr("src.ingest_to_staging.PROJECT_DIR", tmp_path)

    assert source_dir_for_environment("TEST") == tmp_path / "data" / "test"
    assert source_dir_for_environment("PRODUCTION") == (
        tmp_path / "data" / "raw"
    )


def test_test_discovery_never_scans_data_raw(tmp_path, monkeypatch):
    test_dir = tmp_path / "data" / "test"
    raw_dir = tmp_path / "data" / "raw"
    test_dir.mkdir(parents=True)
    raw_dir.mkdir(parents=True)
    (test_dir / "test_fixture.xlsx").touch()
    (raw_dir / "online_retail_II.xlsx").touch()

    monkeypatch.setattr("src.ingest_to_staging.PIPELINE_ENV", "TEST")
    monkeypatch.setattr("src.ingest_to_staging.SOURCE_DIR", test_dir)
    monkeypatch.delenv("TEST_SOURCE_FILES", raising=False)

    assert [path.name for path in discover_source_files()] == [
        "test_fixture.xlsx"
    ]


def test_test_discovery_selects_only_explicit_filenames(tmp_path, monkeypatch):
    test_dir = tmp_path / "data" / "test"
    test_dir.mkdir(parents=True)
    (test_dir / "incremental_test.xlsx").touch()
    (test_dir / "incremental_test_v2.xlsx").touch()
    (test_dir / "other.xlsx").touch()

    monkeypatch.setattr("src.ingest_to_staging.PIPELINE_ENV", "TEST")
    monkeypatch.setattr("src.ingest_to_staging.SOURCE_DIR", test_dir)
    monkeypatch.setenv("TEST_SOURCE_FILES", "incremental_test_v2.xlsx")

    assert [path.name for path in discover_source_files()] == [
        "incremental_test_v2.xlsx"
    ]


def test_missing_explicit_test_file_fails_without_fallback(tmp_path, monkeypatch):
    test_dir = tmp_path / "data" / "test"
    test_dir.mkdir(parents=True)
    (test_dir / "available.xlsx").touch()

    monkeypatch.setattr("src.ingest_to_staging.PIPELINE_ENV", "TEST")
    monkeypatch.setattr("src.ingest_to_staging.SOURCE_DIR", test_dir)
    monkeypatch.setenv("TEST_SOURCE_FILES", "missing.xlsx")

    with pytest.raises(ValueError, match="does not exist.*missing.xlsx"):
        discover_source_files()


@pytest.mark.parametrize(
    "selection",
    [
        "../raw/online_retail_II.xlsx",
        r"..\raw\online_retail_II.xlsx",
        "C:\\raw.xlsx",
    ],
)
def test_explicit_test_selection_rejects_paths(tmp_path, monkeypatch, selection):
    test_dir = tmp_path / "data" / "test"
    test_dir.mkdir(parents=True)
    monkeypatch.setattr("src.ingest_to_staging.PIPELINE_ENV", "TEST")
    monkeypatch.setattr("src.ingest_to_staging.SOURCE_DIR", test_dir)
    monkeypatch.setenv("TEST_SOURCE_FILES", selection)

    with pytest.raises(ValueError, match="filenames only"):
        discover_source_files()


def test_explicit_test_selection_rejects_unsupported_extensions(
    tmp_path,
    monkeypatch,
):
    test_dir = tmp_path / "data" / "test"
    test_dir.mkdir(parents=True)
    (test_dir / "fixture.csv").touch()
    monkeypatch.setattr("src.ingest_to_staging.PIPELINE_ENV", "TEST")
    monkeypatch.setattr("src.ingest_to_staging.SOURCE_DIR", test_dir)
    monkeypatch.setenv("TEST_SOURCE_FILES", "fixture.csv")

    with pytest.raises(ValueError, match="only .xlsx"):
        discover_source_files()


def test_explicit_test_selection_rejects_duplicate_filenames(
    tmp_path,
    monkeypatch,
):
    test_dir = tmp_path / "data" / "test"
    test_dir.mkdir(parents=True)
    (test_dir / "fixture.xlsx").touch()
    monkeypatch.setattr("src.ingest_to_staging.PIPELINE_ENV", "TEST")
    monkeypatch.setattr("src.ingest_to_staging.SOURCE_DIR", test_dir)
    monkeypatch.setenv("TEST_SOURCE_FILES", "fixture.xlsx,Fixture.XLSX")

    with pytest.raises(ValueError, match="duplicate filenames"):
        discover_source_files()


def test_production_requires_explicit_file_allowlist(tmp_path, monkeypatch):
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "production.xlsx").touch()
    monkeypatch.setattr("src.ingest_to_staging.PIPELINE_ENV", "PRODUCTION")
    monkeypatch.setattr("src.ingest_to_staging.SOURCE_DIR", raw_dir)
    monkeypatch.setenv("TEST_SOURCE_FILES", "missing.xlsx")
    monkeypatch.delenv("PRODUCTION_SOURCE_FILES", raising=False)

    with pytest.raises(ValueError, match="PRODUCTION_SOURCE_FILES is required"):
        discover_source_files()


def test_unexpected_file_error_is_reported_and_later_files_continue(
    monkeypatch,
    tmp_path,
):
    first_file = tmp_path / "first.xlsx"
    second_file = tmp_path / "second.xlsx"
    monkeypatch.setattr(
        ingest_to_staging,
        "discover_source_files",
        lambda: [first_file, second_file],
    )
    process_file = Mock(
        side_effect=[
            OSError("synthetic file read failure"),
            {
                "file_name": second_file.name,
                "status": "SUCCESS",
                "source_count": 2,
                "loaded_count": 2,
                "source_file_id": 5,
                "error_message": None,
            },
        ]
    )
    monkeypatch.setattr(ingest_to_staging, "process_source_file", process_file)

    summary = ingest_to_staging.main(
        "00000000-0000-0000-0000-000000000001"
    )

    assert summary["discovered"] == 2
    assert summary["failed"] == 1
    assert summary["successful"] == 1
    assert summary["source_count"] == 2
    assert summary["loaded_count"] == 2
    assert summary["file_results"][0]["file_name"] == first_file.name
    assert summary["file_results"][0]["error_message"] == (
        "synthetic file read failure"
    )
    process_file.assert_any_call(
        file_path=first_file,
        etl_run_id="00000000-0000-0000-0000-000000000001",
    )
    process_file.assert_any_call(
        file_path=second_file,
        etl_run_id="00000000-0000-0000-0000-000000000001",
    )


@pytest.mark.parametrize("run_status", [
    "SUCCESS",
    "PARTIAL_SUCCESS",
    "FAILED",
    None,
])
def test_ingestion_rejects_non_running_etl_run_before_registration(run_status):
    class Result:
        def scalar_one_or_none(self):
            return run_status

    class Connection:
        def __init__(self):
            self.statements = []

        def execute(self, statement, params=None):
            self.statements.append(str(statement))
            return Result()

    connection = Connection()
    with pytest.raises(ValueError, match="RUNNING status"):
        _require_running_etl_run(
            connection,
            "00000000-0000-0000-0000-000000000001",
        )

    assert len(connection.statements) == 1
    assert "UPDLOCK, HOLDLOCK" in connection.statements[0]
    assert "INSERT INTO" not in connection.statements[0].upper()


def test_production_selects_only_explicit_files_and_supports_multiple(
    tmp_path,
    monkeypatch,
):
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    for name in ["approved_b.xlsx", "approved_a.XLSX", "unlisted.xlsx"]:
        (raw_dir / name).touch()

    monkeypatch.setattr("src.ingest_to_staging.PIPELINE_ENV", "PRODUCTION")
    monkeypatch.setattr("src.ingest_to_staging.SOURCE_DIR", raw_dir)
    monkeypatch.setenv("TEST_SOURCE_FILES", "missing-test-file.xlsx")
    monkeypatch.setenv(
        "PRODUCTION_SOURCE_FILES",
        "approved_b.xlsx,approved_a.XLSX",
    )

    assert [path.name for path in discover_source_files()] == [
        "approved_a.XLSX",
        "approved_b.xlsx",
    ]


@pytest.mark.parametrize(
    "selection",
    [
        "",
        "approved.xlsx,",
        "../raw.xlsx",
        r"..\raw.xlsx",
        "C:\\raw.xlsx",
        "approved.csv",
        "approved.xlsx,Approved.XLSX",
        "missing.xlsx",
    ],
)
def test_production_rejects_invalid_explicit_file_allowlist(
    tmp_path,
    monkeypatch,
    selection,
):
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "approved.xlsx").touch()
    monkeypatch.setattr("src.ingest_to_staging.PIPELINE_ENV", "PRODUCTION")
    monkeypatch.setattr("src.ingest_to_staging.SOURCE_DIR", raw_dir)
    monkeypatch.setenv("PRODUCTION_SOURCE_FILES", selection)

    with pytest.raises(ValueError, match="PRODUCTION_SOURCE_FILES"):
        discover_source_files()

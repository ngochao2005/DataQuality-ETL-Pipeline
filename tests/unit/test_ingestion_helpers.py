import hashlib
from datetime import datetime, date
from pathlib import Path

import pytest
from openpyxl import Workbook

from src.ingest_to_staging import (
    REQUIRED_COLUMNS,
    calculate_file_hash,
    convert_to_raw_string,
    discover_source_files,
    get_cell_value,
    validate_workbook,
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

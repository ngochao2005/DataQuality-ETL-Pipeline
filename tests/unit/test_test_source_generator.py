from openpyxl import load_workbook

from scripts import create_test_source


def test_test_source_generator_writes_workbook_under_test_data(
    monkeypatch,
    tmp_path,
):
    monkeypatch.setattr(create_test_source, "PROJECT_DIR", tmp_path)
    output_file = tmp_path / "data" / "test" / "incremental_test.xlsx"
    monkeypatch.setattr(create_test_source, "OUTPUT_FILE", output_file)

    create_test_source.main()

    assert output_file.is_file()
    assert not (tmp_path / "data" / "raw" / output_file.name).exists()

    workbook = load_workbook(output_file, read_only=True, data_only=True)
    try:
        worksheet = workbook["TestData"]
        rows = list(worksheet.iter_rows(values_only=True))
    finally:
        workbook.close()

    assert list(rows[0]) == create_test_source.HEADERS
    assert len(rows) - 1 == len(create_test_source.TEST_DATA)
    assert [list(row) for row in rows[1:]] == create_test_source.TEST_DATA

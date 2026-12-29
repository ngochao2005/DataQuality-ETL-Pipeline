from contextlib import contextmanager

import pytest

from src import load_dimensions_incremental as dimension_loader


class _Result:
    def __init__(self, scalar=None, mapping=None):
        self._scalar = scalar
        self._mapping = mapping

    def scalar_one(self):
        return self._scalar

    def mappings(self):
        return self

    def one(self):
        return self._mapping


class _Connection:
    def __init__(self):
        self.statements = []
        self.dimension_count_calls = 0

    def execute(self, statement, params=None):
        sql = str(statement)
        self.statements.append((sql, params or {}))

        if "ETLExecutionLog WITH (UPDLOCK, HOLDLOCK)" in sql:
            return _Result(scalar=1)
        if "AS DateCount" in sql:
            self.dimension_count_calls += 1
            count = self.dimension_count_calls
            return _Result(
                mapping={
                    "DateCount": count,
                    "ProductCount": count,
                    "CustomerCount": count,
                    "CountryCount": count,
                }
            )
        if "WHERE CustomerKey = 0" in sql:
            return _Result(scalar=1)
        return _Result(scalar=0)


class _Engine:
    def __init__(self):
        self.connection = _Connection()
        self.begin_count = 0

    @contextmanager
    def begin(self):
        self.begin_count += 1
        yield self.connection


@pytest.fixture
def fake_engine(monkeypatch):
    engine = _Engine()
    monkeypatch.setattr(dimension_loader, "engine", engine)
    return engine


def test_scoped_dimension_sql_filters_all_four_source_scans(
    fake_engine,
):
    run_id = "00000000-0000-0000-0000-000000000123"

    result = dimension_loader.load_dimensions_incremental(
        run_id,
        source_run_id=run_id,
    )

    load_sql, params = next(
        (sql, params)
        for sql, params in fake_engine.connection.statements
        if "INSERT INTO dw_test.DimDate" in sql
    )
    assert load_sql.count(":source_run_id") == 4
    assert "AND ETLRunID = :source_run_id" in load_sql
    assert load_sql.count("AND R.ETLRunID = :source_run_id") == 2
    assert "WHERE ETLRunID = :source_run_id" in load_sql
    assert params == {"source_run_id": run_id}
    assert result["status"] == "SUCCESS"


def test_default_dimension_load_keeps_unscoped_sql_and_natural_key_checks(
    fake_engine,
):
    run_id = "00000000-0000-0000-0000-000000000124"

    result = dimension_loader.load_dimensions_incremental(run_id)

    load_sql, params = next(
        (sql, params)
        for sql, params in fake_engine.connection.statements
        if "INSERT INTO dw_test.DimDate" in sql
    )
    assert load_sql == dimension_loader.LOAD_DIMENSIONS_SQL
    assert ":source_run_id" not in load_sql
    assert params == {}
    for dimension in (
        "DimDate",
        "DimCountry",
        "DimCustomer",
        "DimProductService",
    ):
        assert f"INSERT INTO dw_test.{dimension}" in load_sql
    assert load_sql.count("NOT EXISTS (") == 4
    for natural_key_predicate in (
        "D.FullDate = DS.FullDate",
        "D.CountryName = LTRIM(RTRIM(R.CountryRaw))",
        "D.CustomerID = LTRIM(RTRIM(R.CustomerIDRaw))",
        "D.StockCode = C.StockCode",
    ):
        assert natural_key_predicate in load_sql
    assert result["status"] == "SUCCESS"


def test_scoped_dimension_load_requires_its_own_test_run(
    fake_engine,
):
    run_id = "00000000-0000-0000-0000-000000000125"
    other_run_id = "00000000-0000-0000-0000-000000000126"

    with pytest.raises(ValueError, match="own ETL Run ID"):
        dimension_loader.load_dimensions_incremental(
            run_id,
            source_run_id=other_run_id,
        )

    assert fake_engine.begin_count == 0


def test_source_scope_is_rejected_outside_test_before_database_access(
    fake_engine,
    monkeypatch,
):
    monkeypatch.setattr(dimension_loader, "PIPELINE_ENV", "PRODUCTION")
    run_id = "00000000-0000-0000-0000-000000000127"

    with pytest.raises(ValueError, match="TEST-only"):
        dimension_loader.load_dimensions_incremental(
            run_id,
            source_run_id=run_id,
        )

    assert fake_engine.begin_count == 0

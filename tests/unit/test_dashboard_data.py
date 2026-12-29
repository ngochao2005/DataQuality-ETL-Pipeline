from datetime import date

import pandas as pd
import pytest
from sqlalchemy.sql.elements import TextClause

from dashboard import data


def test_query_builder_uses_only_the_selected_mart_views():
    queries = data.build_dashboard_queries("mart_test")

    for query in vars(queries).values():
        assert query.lstrip().startswith("SELECT")
        assert "[mart_test].[vw_" in query
        assert "INSERT " not in query.upper()
        assert "UPDATE " not in query.upper()
        assert "DELETE " not in query.upper()
        assert "EXEC " not in query.upper()


def test_query_builder_rejects_unapproved_schema_names():
    with pytest.raises(ValueError, match="approved Data Mart"):
        data.build_dashboard_queries("etl_test; DROP TABLE dw_test.Fact")


def test_dashboard_query_set_covers_all_six_existing_views():
    queries = data.build_dashboard_queries("mart")
    query_text = "\n".join(vars(queries).values())

    for view_name in (
        "vw_ETLRunMonitoring",
        "vw_DataQualityMonitoring",
        "vw_DataQualitySummary",
        "vw_DailySalesSummary",
        "vw_ProductSalesSummary",
        "vw_CountrySalesSummary",
    ):
        assert f"[mart].[{view_name}]" in query_text


def test_sales_query_uses_bound_date_parameters():
    query = data.build_dashboard_queries("mart_test").daily_sales

    assert ":date_from" in query
    assert ":date_to" in query
    assert "GrossSalesAmount" in query
    assert "NORMAL_TRANSACTION" not in query


def test_reversed_date_range_is_rejected_before_query():
    with pytest.raises(ValueError, match="on or before"):
        data.validate_date_range(date(2026, 12, 29), date(2026, 12, 28))


def test_valid_optional_date_ranges_are_accepted():
    data.validate_date_range(None, None)
    data.validate_date_range(date(2026, 1, 1), date(2026, 12, 28))


def test_read_frame_executes_parameterized_statement(monkeypatch):
    seen = {}

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    class Engine:
        def connect(self):
            return Connection()

    def fake_read_sql_query(statement, connection, params):
        seen["statement"] = statement
        seen["connection"] = connection
        seen["params"] = params
        return pd.DataFrame({"RuleCode": ["DQ001"]})

    monkeypatch.setattr(data.pd, "read_sql_query", fake_read_sql_query)
    frame = data._read_frame(
        Engine(),
        data.build_dashboard_queries("mart_test").quality_details,
        {"etl_run_id": "run-id"},
    )

    assert isinstance(seen["statement"], TextClause)
    assert seen["connection"] is not None
    assert seen["params"] == {"etl_run_id": "run-id"}
    assert frame.loc[0, "RuleCode"] == "DQ001"


def test_read_error_does_not_expose_driver_details():
    class Engine:
        def connect(self):
            raise RuntimeError("server=private-host; password=do-not-show")

    with pytest.raises(data.DashboardReadError) as raised:
        data._read_frame(Engine(), "SELECT 1")

    assert "private-host" not in str(raised.value)
    assert "do-not-show" not in str(raised.value)

"""Read-only query and mapping helpers for the Streamlit dashboard."""

from dataclasses import dataclass
from datetime import date

import pandas as pd
from sqlalchemy import text


ALLOWED_MART_SCHEMAS = frozenset({"mart", "mart_test"})


class DashboardReadError(RuntimeError):
    """A Data Mart query could not be completed."""


@dataclass(frozen=True)
class DashboardQueries:
    run_status_counts: str
    recent_runs: str
    recent_quality_summary: str
    quality_details: str
    daily_sales: str
    product_sales: str
    country_sales: str


def build_dashboard_queries(schema: str) -> DashboardQueries:
    """Build fixed SELECT statements for one approved mart schema."""

    if schema not in ALLOWED_MART_SCHEMAS:
        raise ValueError("Dashboard schema is not an approved Data Mart schema.")

    runs = f"[{schema}].[vw_ETLRunMonitoring]"
    quality = f"[{schema}].[vw_DataQualityMonitoring]"
    quality_summary = f"[{schema}].[vw_DataQualitySummary]"
    daily = f"[{schema}].[vw_DailySalesSummary]"
    products = f"[{schema}].[vw_ProductSalesSummary]"
    countries = f"[{schema}].[vw_CountrySalesSummary]"

    return DashboardQueries(
        run_status_counts=f"""
            SELECT RunStatus, COUNT_BIG(*) AS RunCount
            FROM {runs}
            GROUP BY RunStatus
            ORDER BY RunStatus
        """,
        recent_runs=f"""
            SELECT TOP (100)
                ETLRunID, PipelineName, StartTime, EndTime, DurationSeconds,
                RunStatus, SourceRecordCount, LoadedRecordCount,
                RejectedRecordCount
            FROM {runs}
            ORDER BY StartTime DESC
        """,
        recent_quality_summary=f"""
            SELECT TOP (100)
                q.ETLRunID, q.TotalRulesExecuted, q.TotalRuleViolations,
                q.ErrorViolations, q.WarningViolations, q.AveragePassRate,
                r.StartTime
            FROM {quality_summary} AS q
            INNER JOIN {runs} AS r ON r.ETLRunID = q.ETLRunID
            ORDER BY r.StartTime DESC
        """,
        quality_details=f"""
            SELECT
                ETLRunID, RuleCode, RuleName, RuleCategory, Severity,
                TotalRecords, PassedRecords, FailedRecords, PassRate,
                FailRate, MonitoringStatus
            FROM {quality}
            WHERE ETLRunID = :etl_run_id
            ORDER BY RuleCategory, Severity, RuleCode
        """,
        daily_sales=f"""
            SELECT
                FullDate, [Year], Quarter, [Month], MonthName,
                TotalTransactions, NormalQuantity, GrossSalesAmount
            FROM {daily}
            WHERE (:date_from IS NULL OR FullDate >= :date_from)
              AND (:date_to IS NULL OR FullDate <= :date_to)
            ORDER BY FullDate
        """,
        product_sales=f"""
            SELECT TOP (20)
                StockCode, ProductDescription, ProductType, IsSpecialItem,
                TotalTransactionLines, TotalQuantitySold, GrossSalesAmount
            FROM {products}
            ORDER BY GrossSalesAmount DESC, StockCode
        """,
        country_sales=f"""
            SELECT TOP (20)
                CountryName, TotalTransactionLines, TotalQuantitySold,
                GrossSalesAmount
            FROM {countries}
            ORDER BY GrossSalesAmount DESC, CountryName
        """,
    )


def validate_date_range(
    date_from: date | None,
    date_to: date | None,
) -> None:
    """Reject a reversed optional date range before sending a query."""

    if date_from is not None and date_to is not None and date_from > date_to:
        raise ValueError("Start date must be on or before end date.")


def _read_frame(engine, query: str, parameters: dict | None = None) -> pd.DataFrame:
    try:
        with engine.connect() as connection:
            return pd.read_sql_query(
                text(query),
                connection,
                params=parameters or {},
            )
    except Exception:
        # Driver exceptions can contain host or authentication details.
        raise DashboardReadError(
            "A Data Mart view could not be read. Check the configured target, "
            "SQL Server availability, and SELECT access to the mart views."
        ) from None


def load_overview(engine, schema: str) -> dict[str, pd.DataFrame]:
    """Read monitoring and ranking data from the approved mart views."""

    queries = build_dashboard_queries(schema)
    return {
        "run_status_counts": _read_frame(engine, queries.run_status_counts),
        "recent_runs": _read_frame(engine, queries.recent_runs),
        "recent_quality_summary": _read_frame(
            engine,
            queries.recent_quality_summary,
        ),
        "product_sales": _read_frame(engine, queries.product_sales),
        "country_sales": _read_frame(engine, queries.country_sales),
    }


def load_daily_sales(
    engine,
    schema: str,
    date_from: date | None = None,
    date_to: date | None = None,
) -> pd.DataFrame:
    validate_date_range(date_from, date_to)
    query = build_dashboard_queries(schema).daily_sales
    return _read_frame(
        engine,
        query,
        {"date_from": date_from, "date_to": date_to},
    )


def load_quality_details(
    engine,
    schema: str,
    etl_run_id: str,
) -> pd.DataFrame:
    query = build_dashboard_queries(schema).quality_details
    return _read_frame(engine, query, {"etl_run_id": etl_run_id})

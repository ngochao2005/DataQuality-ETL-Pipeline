"""Streamlit presentation layer for the existing SQL Data Mart views."""

import pandas as pd
import streamlit as st

from dashboard.data import (
    DashboardReadError,
    load_daily_sales,
    load_overview,
    load_quality_details,
)


st.set_page_config(
    page_title="Online Retail ETL Monitor",
    page_icon="📊",
    layout="wide",
)


def _load_runtime_configuration():
    """Import database settings only when the dashboard is started."""

    try:
        from src.config import PIPELINE_ENV
        from src.database import engine
    except Exception:
        return None, None

    schema = "mart_test" if PIPELINE_ENV == "TEST" else "mart"
    return PIPELINE_ENV, (engine, schema)


def _display_empty_state(frame: pd.DataFrame, message: str) -> None:
    if frame.empty:
        st.info(message)


def main() -> None:
    st.title("Online Retail · ETL & Data Quality")
    st.caption(
        "Read-only view of the SQL Server Data Mart. Values are loaded from "
        "the selected environment; no sample metrics are embedded."
    )

    environment, target = _load_runtime_configuration()
    if environment is None or target is None:
        st.error(
            "Dashboard data is unavailable. Set the project environment and "
            "database configuration before starting the app; configuration "
            "values and credentials are not displayed here."
        )
        st.stop()

    engine, schema = target
    if environment == "TEST":
        st.info(f"Environment: TEST · Data Mart: {schema}")
    else:
        st.warning(f"Environment: PRODUCTION · Data Mart: {schema}")

    try:
        overview = load_overview(engine, schema)
    except DashboardReadError:
        st.error(
            "Not connected to readable Data Mart views. Check the selected "
            "environment, SQL Server availability, and read access. No query "
            "details or credentials are shown."
        )
        st.stop()

    status_counts = overview["run_status_counts"]
    count_by_status = {
        str(row.RunStatus): int(row.RunCount)
        for row in status_counts.itertuples(index=False)
    }
    total_runs = sum(count_by_status.values())

    st.subheader("ETL monitoring")
    status_columns = st.columns(4)
    status_columns[0].metric("Total runs", f"{total_runs:,}")
    for column, status in zip(
        status_columns[1:],
        ("SUCCESS", "PARTIAL_SUCCESS", "FAILED"),
    ):
        column.metric(status.replace("_", " "), f"{count_by_status.get(status, 0):,}")

    st.caption("Run counts cover the rows visible through the ETL monitoring view.")
    st.dataframe(overview["recent_runs"], use_container_width=True, hide_index=True)

    st.subheader("Data quality monitoring")
    quality_summary = overview["recent_quality_summary"]
    _display_empty_state(quality_summary, "No Data Quality summary rows are available.")
    if not quality_summary.empty:
        run_ids = quality_summary["ETLRunID"].astype(str).tolist()
        selected_run_id = st.selectbox(
            "ETL run",
            run_ids,
            format_func=lambda run_id: run_id,
        )
        selected_summary = quality_summary.loc[
            quality_summary["ETLRunID"].astype(str) == selected_run_id
        ].iloc[0]
        quality_columns = st.columns(4)
        quality_columns[0].metric(
            "Rule violations",
            f"{int(selected_summary['TotalRuleViolations']):,}",
        )
        quality_columns[1].metric(
            "Critical severity violations",
            f"{int(selected_summary['ErrorViolations']):,}",
        )
        quality_columns[2].metric(
            "Warning severity violations",
            f"{int(selected_summary['WarningViolations']):,}",
        )
        quality_columns[3].metric(
            "Average rule pass rate",
            f"{float(selected_summary['AveragePassRate']):.2f}%",
        )
        st.caption(
            "Violation totals sum rule-level counts, so one source row may "
            "appear under multiple rules. Average pass rate is unweighted. "
            "Critical/warning labels follow the view's ERROR/WARNING severity."
        )
        try:
            details = load_quality_details(engine, schema, selected_run_id)
        except DashboardReadError:
            st.error("Rule detail rows could not be read from the Data Mart.")
        else:
            st.dataframe(details, use_container_width=True, hide_index=True)

    st.subheader("Sales overview")
    date_range = st.date_input(
        "Daily sales date range (optional)",
        value=(),
        help="The filter applies to daily sales only. Product and country views are lifetime aggregates.",
    )
    has_complete_range = (
        isinstance(date_range, (tuple, list)) and len(date_range) == 2
    )
    date_from = date_range[0] if has_complete_range else None
    date_to = date_range[1] if has_complete_range else None
    try:
        daily_sales = load_daily_sales(engine, schema, date_from, date_to)
    except DashboardReadError:
        st.error("Daily sales rows could not be read from the Data Mart.")
        daily_sales = pd.DataFrame()

    if not daily_sales.empty:
        gross_sales = pd.to_numeric(
            daily_sales["GrossSalesAmount"], errors="coerce"
        ).sum()
        normal_quantity = pd.to_numeric(
            daily_sales["NormalQuantity"], errors="coerce"
        ).sum()
        fact_lines = pd.to_numeric(
            daily_sales["TotalTransactions"], errors="coerce"
        ).sum()
        sales_columns = st.columns(3)
        sales_columns[0].metric(
            "Gross sales · normal transactions",
            f"{gross_sales:,.2f}",
        )
        sales_columns[1].metric("Normal transaction quantity", f"{normal_quantity:,.0f}")
        sales_columns[2].metric("Fact lines · all transaction types", f"{fact_lines:,.0f}")
        st.caption(
            "GrossSalesAmount includes NORMAL_TRANSACTION rows only; it is "
            "not net sales. Fact line count includes all transaction types."
        )
        st.line_chart(
            daily_sales.set_index("FullDate")[
                ["GrossSalesAmount", "NormalQuantity"]
            ]
        )
    else:
        _display_empty_state(daily_sales, "No daily sales rows match this date range.")

    product_column, country_column = st.columns(2)
    with product_column:
        st.markdown("#### Top products by normal gross sales")
        _display_empty_state(
            overview["product_sales"],
            "No product sales rows are available.",
        )
        if not overview["product_sales"].empty:
            st.bar_chart(
                overview["product_sales"].set_index("StockCode")[
                    "GrossSalesAmount"
                ]
            )
            st.dataframe(
                overview["product_sales"],
                use_container_width=True,
                hide_index=True,
            )
    with country_column:
        st.markdown("#### Top countries by normal gross sales")
        _display_empty_state(
            overview["country_sales"],
            "No country sales rows are available.",
        )
        if not overview["country_sales"].empty:
            st.bar_chart(
                overview["country_sales"].set_index("CountryName")[
                    "GrossSalesAmount"
                ]
            )
            st.dataframe(
                overview["country_sales"],
                use_container_width=True,
                hide_index=True,
            )


if __name__ == "__main__":
    main()


from __future__ import annotations

import inspect
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

from src import load_fact_incremental as fact_loader
from src import detect_duplicates as duplicate_detector
from src.fact_candidate_validation import candidate_classification_select


def _normalize_sql(sql: str) -> str:
    """Normalize whitespace for stable SQL contract assertions."""
    return re.sub(r"\s+", " ", sql).strip().upper()


def test_candidates_are_scoped_to_requested_etl_run():
    sql = _normalize_sql(fact_loader.CREATE_CANDIDATES_SQL)

    assert "FROM" in sql
    assert "WHERE R.ETLRUNID = :ETL_RUN_ID" in sql


def test_candidates_do_not_deduplicate_by_business_fields():
    """
    Different source records with identical business values must remain
    independently eligible for loading.
    """
    sql = _normalize_sql(fact_loader.CREATE_CANDIDATES_SQL)

    # Candidate selection must not collapse rows using ROW_NUMBER,
    # PARTITION BY, or GROUP BY over business fields.
    assert "ROW_NUMBER()" not in sql
    assert "PARTITION BY" not in sql
    assert "GROUP BY" not in sql

    # The SQL must not compare business fields against existing Fact rows.
    assert "F.INVOICE" not in sql
    assert "F.STOCKCODE" not in sql
    assert "F.QUANTITY" not in sql
    assert "F.INVOICEDATE" not in sql
    assert "F.PRICE" not in sql


def test_candidates_exclude_raw_records_already_in_fact():
    sql = _normalize_sql(fact_loader.CREATE_CANDIDATES_SQL)

    assert re.search(
        r"NOT EXISTS\s*\(\s*SELECT 1\s+FROM "
        + re.escape(fact_loader.FACT_TABLE.upper())
        + r"\s+AS F\s+WHERE F.RAWRECORDID = R.RAWRECORDID",
        sql,
    )


def test_candidates_exclude_raw_records_already_in_reject():
    sql = _normalize_sql(fact_loader.CREATE_CANDIDATES_SQL)

    assert re.search(
        r"NOT EXISTS\s*\(\s*SELECT 1\s+FROM "
        + re.escape(fact_loader.REJECT_TABLE.upper())
        + r"\s+AS RJ\s+WHERE RJ.RAWRECORDID = R.RAWRECORDID",
        sql,
    )


def test_candidates_exclude_only_duplicate_excess_for_the_same_source_run():
    sql = _normalize_sql(fact_loader.CREATE_CANDIDATES_SQL)

    assert re.search(
        r"NOT EXISTS\s*\(\s*SELECT 1\s+FROM "
        + re.escape(fact_loader.DUPLICATE_TABLE.upper())
        + r"\s+AS D\s+WHERE D.ETLRUNID = R.ETLRUNID\s+"
        + r"AND D.RAWRECORDID = R.RAWRECORDID",
        sql,
    )
    # The representative is absent from ETLDuplicateRecords by schema
    # semantics, so this exclusion does not remove it.
    assert "D.KEPTRAWRECORDID" not in sql


def test_duplicate_detection_keeps_lowest_raw_id_and_records_only_excess():
    sql = _normalize_sql(str(duplicate_detector.DETECT_DUPLICATES_SQL))
    raw_fields = (
        "INVOICERAW",
        "STOCKCODERAW",
        "DESCRIPTIONRAW",
        "QUANTITYRAW",
        "INVOICEDATERAW",
        "PRICERAW",
        "CUSTOMERIDRAW",
        "COUNTRYRAW",
    )

    assert "MIN(RAWRECORDID) OVER" in sql
    assert "ORDER BY RAWRECORDID" in sql
    assert "WHERE ROWNUMBER > 1" in sql
    assert "WHERE ETLRUNID = :ETL_RUN_ID" in sql
    assert all(field in sql for field in raw_fields)


def test_duplicate_table_ddl_rejects_invalid_group_and_self_rows():
    project_root = Path(fact_loader.__file__).resolve().parents[1]
    for setup_name in ("test_setup.sql", "production_setup.sql"):
        setup_sql = (project_root / "sql" / setup_name).read_text(
            encoding="utf-8"
        ).upper()
        assert re.search(r"CHECK\s*\(\s*GROUPRECORDCOUNT\s*>\s*1\s*\)", setup_sql)
        assert re.search(
            r"CHECK\s*\(\s*RAWRECORDID\s*<>\s*KEPTRAWRECORDID\s*\)",
            setup_sql,
        )


def test_duplicate_excess_remains_excluded_on_repeated_fact_candidate_builds():
    sql = _normalize_sql(fact_loader.CREATE_CANDIDATES_SQL)
    assert f"FROM {fact_loader.DUPLICATE_TABLE.upper()} AS D" in sql
    assert "D.ETLRUNID = R.ETLRUNID" in sql
    assert "D.RAWRECORDID = R.RAWRECORDID" in sql
    assert f"FROM {fact_loader.FACT_TABLE.upper()} AS F" in sql
    assert "F.RAWRECORDID = R.RAWRECORDID" in sql


def test_duplicate_detection_completion_marker_is_checked_before_candidates():
    source = inspect.getsource(fact_loader.load_incremental_fact)
    normalized_source = _normalize_sql(source)
    status_sql = _normalize_sql(fact_loader.DUPLICATE_DETECTION_STATUS_SQL)

    assert "RULECODE = 'DQ012'" in status_sql
    assert "SOURCEETLRUNID" not in status_sql
    assert normalized_source.index("DUPLICATE_DETECTION_STATUS_SQL") < normalized_source.index(
        "_PREPARE_INCREMENTAL_CANDIDATES("
    )


@pytest.mark.parametrize(
    (
        "source_count",
        "result_count",
        "excess_count",
        "inventory_count",
        "invalid_count",
        "allowed",
    ),
    [
        (0, 0, 0, 0, 0, True),
        (0, 1, 0, 0, 0, False),
        (1, 1, 0, 0, 0, True),
        (1, 0, 0, 0, 0, False),
        (2, 2, 1, 0, 0, False),
        (2, 1, 1, 1, 1, False),
    ],
)
def test_duplicate_detection_marker_distinguishes_empty_and_unchecked_runs(
    source_count,
    result_count,
    excess_count,
    inventory_count,
    invalid_count,
    allowed,
):
    if allowed:
        fact_loader._require_duplicate_detection(
            source_count,
            result_count,
            excess_count,
            inventory_count,
            invalid_count,
        )
    else:
        with pytest.raises(RuntimeError):
            fact_loader._require_duplicate_detection(
                source_count,
                result_count,
                excess_count,
                inventory_count,
                invalid_count,
            )


def test_duplicate_inventory_checks_detected_count_and_source_run_membership():
    sql = _normalize_sql(fact_loader.DUPLICATE_DETECTION_STATUS_SQL)
    assert "DQ.FAILEDRECORDS" in sql
    assert "D.GROUPRECORDCOUNT <= 1" in sql
    assert "D.RAWRECORDID = D.KEPTRAWRECORDID" in sql
    assert "R.ETLRUNID = D.ETLRUNID" in sql
    assert "K.ETLRUNID = D.ETLRUNID" in sql


def test_candidate_raw_record_id_is_unique_in_temp_table():
    sql = _normalize_sql(fact_loader.CREATE_CANDIDATE_INDEX_SQL)

    assert "CREATE UNIQUE CLUSTERED INDEX" in sql
    assert "ON #INCREMENTALCANDIDATES(RAWRECORDID)" in sql


def test_candidate_temp_table_is_created_in_unparameterized_session_scope():
    create_sql = _normalize_sql(fact_loader.CREATE_CANDIDATE_TABLE_SQL)

    assert "CREATE TABLE #INCREMENTALCANDIDATES" in create_sql
    assert ":ETL_RUN_ID" not in create_sql
    assert "RAWRECORDID BIGINT NOT NULL" in create_sql
    assert "RAWRECORDID BIGINT IDENTITY" not in create_sql
    assert "SOURCEETLRUNID UNIQUEIDENTIFIER NOT NULL" in create_sql
    for column, sql_type in (
        ("INVOICERAW", "NVARCHAR(100)"),
        ("STOCKCODERAW", "NVARCHAR(100)"),
        ("DESCRIPTIONRAW", "NVARCHAR(500)"),
        ("QUANTITYRAW", "NVARCHAR(100)"),
        ("INVOICEDATERAW", "NVARCHAR(100)"),
        ("PRICERAW", "NVARCHAR(100)"),
        ("CUSTOMERIDRAW", "NVARCHAR(100)"),
        ("COUNTRYRAW", "NVARCHAR(200)"),
    ):
        assert f"{column} {sql_type} COLLATE DATABASE_DEFAULT NULL" in create_sql
    assert not re.search(
        r"SELECT .* INTO #INCREMENTALCANDIDATES",
        _normalize_sql(fact_loader.CREATE_CANDIDATES_SQL),
    )
    assert "INSERT INTO #INCREMENTALCANDIDATES" in _normalize_sql(
        fact_loader.CREATE_CANDIDATES_SQL
    )


class _CandidateBuildResult:
    def scalar_one(self):
        return 2


class _CandidateBuildConnection:
    def __init__(self, fail_on=None):
        self.statements = []
        self.fail_on = fail_on

    def execute(self, statement, params=None):
        sql = str(statement)
        self.statements.append((sql, params))
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("synthetic candidate build failure")
        return _CandidateBuildResult()


def test_candidate_table_create_populate_count_classify_and_drop_share_connection():
    connection = _CandidateBuildConnection()

    count = fact_loader._prepare_incremental_candidates(
        connection,
        "00000000-0000-0000-0000-000000000001",
    )

    assert count == 2
    statements = [_normalize_sql(sql) for sql, _ in connection.statements]
    assert "CREATE TABLE #INCREMENTALCANDIDATES" in statements[0]
    assert "INSERT INTO #INCREMENTALCANDIDATES" in statements[1]
    assert connection.statements[1][1] == {
        "etl_run_id": "00000000-0000-0000-0000-000000000001"
    }
    assert "CREATE UNIQUE CLUSTERED INDEX" in statements[2]
    assert "SELECT COUNT_BIG(*) FROM #INCREMENTALCANDIDATES" in statements[3]
    assert "SELECT CANDIDATECLASSIFICATION.* INTO #CLASSIFIEDCANDIDATES" in statements[4]
    assert statements[5] == "DROP TABLE IF EXISTS #INCREMENTALCANDIDATES"


def test_candidate_temp_table_is_dropped_when_population_fails():
    connection = _CandidateBuildConnection(
        fail_on="INSERT INTO #IncrementalCandidates"
    )

    with pytest.raises(RuntimeError, match="synthetic candidate build failure"):
        fact_loader._prepare_incremental_candidates(
            connection,
            "00000000-0000-0000-0000-000000000001",
        )

    assert _normalize_sql(connection.statements[-1][0]) == (
        "DROP TABLE IF EXISTS #INCREMENTALCANDIDATES"
    )


def test_negative_prices_are_invalid_in_shared_initial_and_reprocess_classifier():
    initial_sql = _normalize_sql(
        candidate_classification_select("#IncrementalCandidates", "dw_test")
    )
    reprocess_sql = _normalize_sql(
        candidate_classification_select("#ReprocessCandidates", "dw_test")
    )
    approval_sql = _normalize_sql(
        candidate_classification_select("#ApprovalCandidate", "dw_test")
    )

    for sql in (initial_sql, reprocess_sql, approval_sql):
        assert "AS INVALIDNEGATIVEPRICE" in sql
        assert "TRY_CONVERT(DECIMAL(18,4), C.PRICERAW) < 0" in sql
        assert "OR TRY_CONVERT(DECIMAL(18,4), C.PRICERAW) < 0" in sql
    assert "INVALIDNEGATIVEPRICE = 1 THEN 'DQ011'" in _normalize_sql(
        fact_loader.INSERT_REJECTS_SQL
    )
    assert "DQ011: NEGATIVE PRICERAW IS INVALID" in _normalize_sql(
        fact_loader.INSERT_REJECTS_SQL
    )


def test_shared_classifier_accepts_only_internal_schema_and_candidate_names():
    with pytest.raises(ValueError, match="Unsupported internal candidate source"):
        candidate_classification_select("#CallerInput")
    with pytest.raises(ValueError, match="Unsupported internal warehouse schema"):
        candidate_classification_select("#IncrementalCandidates", "dw; DROP TABLE x")

    production_sql = candidate_classification_select("#IncrementalCandidates", "dw")
    assert "dw.DimDate" in production_sql
    assert "dw.FactRetailTransactions" in production_sql


def test_candidate_run_id_remains_a_bound_parameter():
    assert ":etl_run_id" in fact_loader.CREATE_CANDIDATES_SQL
    source = inspect.getsource(fact_loader._prepare_incremental_candidates)
    assert "text(CREATE_CANDIDATES_SQL)" in source
    assert '"etl_run_id": etl_run_id' in source
    assert ".replace(" not in source


def test_fact_loader_uses_configured_production_schema_when_imported():
    env = os.environ.copy()
    env["PIPELINE_ENV"] = "PRODUCTION"
    env["ALLOW_PRODUCTION"] = "YES"

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from src import orchestrator; "
                "from src.load_fact_incremental import FACT_TABLE, "
                "REJECT_TABLE; "
                "print(FACT_TABLE); print(REJECT_TABLE)"
            ),
        ],
        cwd=Path(fact_loader.__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "dw.FactRetailTransactions" in result.stdout
    assert "etl.ETLRejectRecords" in result.stdout


def test_shared_etl_modules_do_not_hardcode_test_schemas():
    project_root = Path(fact_loader.__file__).resolve().parents[1]
    shared_modules = [
        "orchestrator.py",
        "ingest_to_staging.py",
        "validate_data_quality.py",
        "validate_data_quality_warnings.py",
        "detect_duplicates.py",
        "detect_business_exceptions.py",
        "load_dimensions_incremental.py",
        "load_fact_incremental.py",
    ]

    for module_name in shared_modules:
        source = (project_root / "src" / module_name).read_text(
            encoding="utf-8"
        )
        assert not re.search(
            r"\b(?:staging_test|etl_test|dw_test)\s*\.",
            source,
            flags=re.IGNORECASE,
        ), module_name


def test_duplicate_detection_records_without_deleting_source_rows():
    project_root = Path(fact_loader.__file__).resolve().parents[1]
    source = (project_root / "src" / "detect_duplicates.py").read_text(
        encoding="utf-8"
    )

    assert "INSERT INTO" in source.upper()
    assert not re.search(r"\bDELETE\s+FROM\b", source, flags=re.IGNORECASE)


@pytest.mark.parametrize(
    ("candidates", "loaded", "rejected", "status", "outcome"),
    [
        (10, 10, 0, "SUCCESS", "FACTS_LOADED"),
        (10, 7, 3, "PARTIAL_SUCCESS", "LOADED_WITH_REJECTS"),
        (10, 0, 10, "PARTIAL_SUCCESS", "ALL_CANDIDATES_QUARANTINED"),
        (0, 0, 0, "NO_NEW_DATA", "NO_CANDIDATES"),
    ],
)
def test_fact_outcome_classification(
    candidates,
    loaded,
    rejected,
    status,
    outcome,
):
    assert fact_loader._classify_fact_outcome(
        candidates,
        loaded,
        rejected,
    ) == (status, outcome)


@pytest.mark.parametrize(
    ("candidates", "loaded", "rejected"),
    [
        (-1, 0, 0),
        (2, 1, 0),
        (0, 0, 1),
    ],
)
def test_fact_outcome_rejects_unaccounted_counts(candidates, loaded, rejected):
    with pytest.raises((ValueError, RuntimeError)):
        fact_loader._classify_fact_outcome(candidates, loaded, rejected)


def test_fact_loader_does_not_update_etl_run_status():
    source = inspect.getsource(fact_loader.load_incremental_fact)
    assert "UPDATE {LOG_TABLE}" not in source


def test_fact_insert_reports_ids_from_the_current_insert_statement():
    sql = _normalize_sql(fact_loader.INSERT_FACT_SQL)
    source = inspect.getsource(fact_loader.load_incremental_fact)

    assert "OUTPUT INSERTED.RAWRECORDID INTO #INSERTEDFACTRECORDS" in sql
    assert "SELECT RAWRECORDID FROM #INSERTEDFACTRECORDS" in _normalize_sql(
        source
    )
    assert "INSERTED_RAW_IDS != EXPECTED_VALID_IDS" in _normalize_sql(source)
    assert "F.INVOICEDATE <> C.PARSEDINVOICEDATE" in _normalize_sql(source)
    assert "F.UNITPRICE <> C.PARSEDPRICE" in _normalize_sql(source)


class _NoCandidateResult:
    def scalar_one_or_none(self):
        return "RUNNING"

    def scalar_one(self):
        return 0

    def mappings(self):
        return self

    def one(self):
        return {
            "SourceRecordCount": 0,
            "DuplicateDetectionResultCount": 0,
            "DuplicateExcessCount": None,
            "DuplicateInventoryCount": 0,
            "InvalidDuplicateInventoryCount": 0,
        }


class _NoCandidateConnection:
    def __init__(self):
        self.statements = []

    def execute(self, statement, params=None):
        self.statements.append(str(statement))
        return _NoCandidateResult()


class _NoCandidateEngine:
    def __init__(self):
        self.connection = _NoCandidateConnection()

    @contextmanager
    def begin(self):
        yield self.connection


def test_no_fact_candidates_do_not_require_unknown_dimension_row(monkeypatch):
    fake_engine = _NoCandidateEngine()
    monkeypatch.setattr(fact_loader, "engine", fake_engine)

    result = fact_loader.load_incremental_fact(
        "00000000-0000-0000-0000-000000000001"
    )

    assert result["status"] == "NO_NEW_DATA"
    assert result["outcome"] == "NO_CANDIDATES"
    assert result["candidate_count"] == 0
    assert not any(
        "DIMCUSTOMER" in statement.upper()
        for statement in fake_engine.connection.statements
    )

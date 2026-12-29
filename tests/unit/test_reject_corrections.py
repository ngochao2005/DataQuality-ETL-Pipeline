from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime

import pytest

from src import reject_corrections as workflow
from src import reprocess_rejected_records as reprocessor
from src.fact_candidate_validation import (
    UNKNOWN_CUSTOMER_SQL,
    candidate_classification_select,
)


def _correction(**changes):
    row = {
        "CorrectionID": 31,
        "RejectRecordID": 3,
        "RawRecordID": 7,
        "CorrectionStatus": "DRAFT",
        "CorrectionNotes": "Correct invalid quantity",
        "ApprovedBy": None,
        "ApprovedAt": None,
        "AppliedAt": None,
        "CorrectedInvoiceRaw": None,
        "CorrectedStockCodeRaw": None,
        "CorrectedDescriptionRaw": None,
        "CorrectedQuantityRaw": "5",
        "CorrectedInvoiceDateRaw": None,
        "CorrectedPriceRaw": None,
        "CorrectedCustomerIDRaw": None,
        "CorrectedCountryRaw": None,
    }
    row.update(changes)
    return row


class _Result:
    def __init__(self, rows=(), scalar=None):
        self._rows = list(rows)
        self._scalar = scalar

    def mappings(self):
        return self

    def all(self):
        return self._rows

    def scalar_one(self):
        return self._scalar


class _Connection:
    def __init__(self, *, status="NEW", correction_rows=None, candidate_valid=True,
                 candidate_in_fact=False, candidate_invalid_negative_price=False,
                 unknown_count=1, conflict_update=False):
        self.reject = {
            "RejectRecordID": 3,
            "RawRecordID": 7,
            "RejectStatus": status,
            "StagingRawRecordID": 7,
            "PrimaryRuleCode": "DQ004",
            "RejectedAt": datetime(2026, 1, 1),
            "ResolvedAt": None,
            "ReprocessedETLRunID": None,
        }
        self.corrections = list(correction_rows or [])
        self.candidate_valid = candidate_valid
        self.candidate_in_fact = candidate_in_fact
        self.candidate_invalid_negative_price = candidate_invalid_negative_price
        self.unknown_count = unknown_count
        self.conflict_update = conflict_update
        self.executed = []
        self.next_correction_id = max(
            [row["CorrectionID"] for row in self.corrections] + [30]
        ) + 1
        self.writes = 0
        self.approval_temp_table_exists = False
        self.approval_temp_events = []

    def execute(self, statement, params=None):
        sql = str(statement)
        params = params or {}
        self.executed.append((sql, dict(params)))

        if "AS StagingRawRecordID" in sql:
            if params.get("reject_record_id") != self.reject["RejectRecordID"]:
                return _Result()
            return _Result([dict(self.reject)])
        if "SELECT RejectRecordID FROM etl_test.ETLRejectCorrections WHERE CorrectionID" in sql:
            found = [c for c in self.corrections if c["CorrectionID"] == params["correction_id"]]
            return _Result([{"RejectRecordID": c["RejectRecordID"]} for c in found])
        if "CorrectionStatus IN ('DRAFT', 'APPROVED')" in sql:
            return _Result([
                {key: c[key] for key in (
                    "CorrectionID", "RejectRecordID", "RawRecordID", "CorrectionStatus",
                    "ApprovedBy", "ApprovedAt"
                )}
                for c in self.corrections
                if c["RejectRecordID"] == params["reject_record_id"]
                and c["CorrectionStatus"] in {"DRAFT", "APPROVED"}
            ])
        if "CorrectionStatus = 'APPROVED'" in sql and "FROM etl_test.ETLRejectCorrections WITH" in sql:
            found = [
                c for c in self.corrections
                if c["RejectRecordID"] == params["reject_record_id"]
                and c["CorrectionStatus"] == "APPROVED"
            ]
            return _Result([
                {key: c[key] for key in (
                    "CorrectionID", "RejectRecordID", "RawRecordID", "ApprovedBy", "ApprovedAt"
                )}
                for c in found
            ])
        if "FROM etl_test.ETLRejectCorrections WITH (UPDLOCK, HOLDLOCK)" in sql:
            found = [c for c in self.corrections if c["CorrectionID"] == params["correction_id"]]
            return _Result(found)
        if "INSERT INTO etl_test.ETLRejectCorrections" in sql:
            self.writes += 1
            row = _correction(
                CorrectionID=self.next_correction_id,
                RejectRecordID=params["reject_record_id"],
                RawRecordID=params["raw_record_id"],
                CorrectionNotes=params["correction_notes"],
            )
            for field in workflow._CORRECTED_COLUMNS:
                row[workflow._CORRECTED_COLUMNS[field][0]] = params[field]
            self.corrections.append(row)
            return _Result([{"CorrectionID": row["CorrectionID"]}])
        if "SELECT CorrectionID, RejectRecordID, RawRecordID, CorrectionStatus" in sql and "ApprovedBy, ApprovedAt" in sql:
            found = [c for c in self.corrections if c["RejectRecordID"] == params["reject_record_id"]]
            return _Result([
                {key: c[key] for key in (
                    "CorrectionID", "RejectRecordID", "RawRecordID", "CorrectionStatus",
                    "ApprovedBy", "ApprovedAt"
                )}
                for c in found if c["CorrectionStatus"] == "APPROVED"
            ])
        if "DROP TABLE IF EXISTS #ApprovalCandidate" in sql:
            self.approval_temp_table_exists = False
            self.approval_temp_events.append("drop")
            return _Result()
        if "CREATE TABLE #ApprovalCandidate" in sql:
            self.approval_temp_table_exists = True
            self.approval_temp_events.append("create")
            return _Result()
        if "INSERT INTO #ApprovalCandidate" in sql:
            if not self.approval_temp_table_exists:
                raise RuntimeError("Invalid object name '#ApprovalCandidate'.")
            self.approval_temp_events.append("insert")
            return _Result()
        if "FROM #ApprovalCandidate AS C" in sql:
            if not self.approval_temp_table_exists:
                raise RuntimeError("Invalid object name '#ApprovalCandidate'.")
            self.approval_temp_events.append("query")
            return _Result([{
                "RawRecordID": 7,
                "IsValid": self.candidate_valid,
                "InvalidNegativePrice": self.candidate_invalid_negative_price,
                "AlreadyInFact": self.candidate_in_fact,
            }])
        if "FROM dw_test.DimCustomer" in sql and "IsUnknown = 1" in sql:
            return _Result(scalar=self.unknown_count)
        if "UPDATE etl_test.ETLRejectCorrections" in sql and "CorrectionStatus = 'APPROVED'" in sql:
            self.writes += 1
            row = next(c for c in self.corrections if c["CorrectionID"] == params["correction_id"])
            if self.conflict_update or row["CorrectionStatus"] != "DRAFT":
                return _Result()
            row["CorrectionStatus"] = "APPROVED"
            row["ApprovedBy"] = params["approved_by"]
            row["ApprovedAt"] = datetime(2026, 1, 2)
            return _Result([(row["CorrectionID"],)])
        if "UPDATE etl_test.ETLRejectCorrections" in sql and "CorrectionStatus = 'CANCELLED'" in sql:
            self.writes += 1
            row = next(c for c in self.corrections if c["CorrectionID"] == params["correction_id"])
            if self.conflict_update or row["CorrectionStatus"] != "DRAFT":
                return _Result()
            row["CorrectionStatus"] = "CANCELLED"
            return _Result([(row["CorrectionID"],)])
        if "UPDATE etl_test.ETLRejectCorrections" in sql and "CorrectionNotes =" in sql:
            self.writes += 1
            row = next(c for c in self.corrections if c["CorrectionID"] == params["correction_id"])
            if self.conflict_update or row["CorrectionStatus"] != "DRAFT":
                return _Result()
            for key, value in params.items():
                if key in workflow._CORRECTED_COLUMNS:
                    row[workflow._CORRECTED_COLUMNS[key][0]] = value
            if "correction_notes" in params:
                row["CorrectionNotes"] = params["correction_notes"]
            return _Result([(row["CorrectionID"],)])
        if "UPDATE etl_test.ETLRejectRecords" in sql:
            self.writes += 1
            if self.conflict_update or self.reject["RejectStatus"] != params["expected_status"]:
                return _Result()
            self.reject["RejectStatus"] = params["target_status"]
            return _Result([(self.reject["RejectRecordID"],)])
        if "SELECT RejectRecordID, RawRecordID, RejectStatus, PrimaryRuleCode" in sql:
            if params.get("reject_record_id") != self.reject["RejectRecordID"]:
                return _Result()
            return _Result([dict(self.reject)])
        if "SELECT CorrectionID, RejectRecordID, RawRecordID, CorrectionStatus," in sql:
            row = next(c for c in self.corrections if c["CorrectionID"] == params["correction_id"])
            return _Result([{
                "CorrectionID": row["CorrectionID"],
                "RejectRecordID": row["RejectRecordID"],
                "RawRecordID": row["RawRecordID"],
                "CorrectionStatus": row["CorrectionStatus"],
                "HasApprovalIdentity": bool(row["ApprovedBy"]),
                "ApprovedAt": row["ApprovedAt"],
                "AppliedAt": row["AppliedAt"],
            }])
        if "SELECT CorrectionID, RawRecordID, CorrectionStatus," in sql:
            return _Result([
                {
                    "CorrectionID": c["CorrectionID"],
                    "RawRecordID": c["RawRecordID"],
                    "CorrectionStatus": c["CorrectionStatus"],
                    "HasApprovalIdentity": bool(c["ApprovedBy"]),
                    "ApprovedAt": c["ApprovedAt"],
                    "AppliedAt": c["AppliedAt"],
                }
                for c in self.corrections if c["RejectRecordID"] == params["reject_record_id"]
            ])
        return _Result()


class _Engine:
    def __init__(self, **kwargs):
        self.connection = _Connection(**kwargs)
        self.commits = 0
        self.rollbacks = 0

    @contextmanager
    def begin(self):
        try:
            yield self.connection
        except Exception:
            self.rollbacks += 1
            raise
        else:
            self.commits += 1

    @contextmanager
    def connect(self):
        yield self.connection


@pytest.fixture(autouse=True)
def test_environment(monkeypatch):
    monkeypatch.setenv("PIPELINE_ENV", "TEST")
    monkeypatch.setattr(workflow.config, "PIPELINE_ENV", "TEST")
    monkeypatch.setattr(workflow.config, "STAGING_SCHEMA", "staging_test")
    monkeypatch.setattr(workflow.config, "ETL_SCHEMA", "etl_test")
    monkeypatch.setattr(workflow.config, "DW_SCHEMA", "dw_test")


def _install_engine(monkeypatch, **kwargs):
    fake = _Engine(**kwargs)
    monkeypatch.setattr(workflow, "engine", fake)
    return fake


def test_test_only_guard_and_schema_validation(monkeypatch):
    fake = _install_engine(monkeypatch)
    monkeypatch.setenv("PIPELINE_ENV", "PRODUCTION")
    with pytest.raises(RuntimeError, match="TEST"):
        workflow.create_correction(3, 7, correction_notes="x", corrected_quantity_raw="5")
    assert fake.commits == 0

    monkeypatch.setenv("PIPELINE_ENV", "TEST")
    monkeypatch.setattr(workflow.config, "DW_SCHEMA", "dw")
    with pytest.raises(RuntimeError, match="schemas"):
        workflow.get_reject_status(3)


@pytest.mark.parametrize("bad_id", [None, True, False, 0, -1, 1.5, "3"])
def test_invalid_ids_fail_before_transaction(monkeypatch, bad_id):
    fake = _install_engine(monkeypatch)
    with pytest.raises(ValueError, match="positive integer"):
        workflow.create_correction(bad_id, 7, correction_notes="x", corrected_quantity_raw="5")
    assert fake.commits == 0


@pytest.mark.parametrize("operator", [None, "", "   "])
def test_missing_or_empty_operator_fails_before_transaction(monkeypatch, operator):
    fake = _install_engine(monkeypatch)
    if operator is None:
        monkeypatch.delenv("TEST_OPERATOR_ID", raising=False)
    else:
        monkeypatch.setenv("TEST_OPERATOR_ID", operator)
    with pytest.raises(ValueError, match="TEST_OPERATOR_ID"):
        workflow.approve_correction(31)
    assert fake.commits == 0


def test_operator_identity_length_is_checked_against_schema(monkeypatch):
    monkeypatch.setenv("TEST_OPERATOR_ID", "x" * 129)
    with pytest.raises(ValueError, match="128"):
        workflow._operator_id()
    monkeypatch.setenv("TEST_OPERATOR_ID", "operator" + " " * 120)
    assert workflow._operator_id() == "operator"


def test_create_draft_returns_identity_and_binds_values(monkeypatch):
    fake = _install_engine(monkeypatch, status="INVESTIGATING")
    correction_id = workflow.create_correction(
        3, 7, correction_notes="fix quantity", corrected_quantity_raw="5"
    )
    assert correction_id == 31
    sql, params = next((sql, params) for sql, params in fake.connection.executed if "INSERT INTO etl_test.ETLRejectCorrections" in sql)
    assert "'DRAFT'" in sql
    assert params["corrected_quantity_raw"] == "5"
    assert params["correction_notes"] == "fix quantity"
    assert fake.connection.corrections[0]["CorrectionStatus"] == "DRAFT"


def test_correction_lifecycle_requires_investigating_reject(monkeypatch):
    fake = _install_engine(monkeypatch, correction_rows=[_correction()])
    monkeypatch.setenv("TEST_OPERATOR_ID", "test-operator")

    operations = [
        lambda: workflow.create_correction(
            3,
            7,
            correction_notes="fix quantity",
            corrected_quantity_raw="5",
        ),
        lambda: workflow.update_draft_correction(31, correction_notes="updated"),
        lambda: workflow.cancel_draft_correction(31),
        lambda: workflow.approve_correction(31),
    ]
    for operation in operations:
        with pytest.raises(ValueError, match="INVESTIGATING"):
            operation()

    assert fake.connection.writes == 0


@pytest.mark.parametrize("reject_raw,staging_raw", [(8, 8), (7, None)])
def test_create_rejects_raw_record_mismatch(monkeypatch, reject_raw, staging_raw):
    fake = _install_engine(monkeypatch, status="INVESTIGATING")
    fake.connection.reject["RawRecordID"] = reject_raw
    fake.connection.reject["StagingRawRecordID"] = staging_raw
    with pytest.raises(ValueError, match="RawRecordID"):
        workflow.create_correction(3, 7, correction_notes="fix", corrected_quantity_raw="5")
    assert fake.commits == 0


def test_create_rejects_missing_reject_and_non_investigating_reject(monkeypatch):
    fake = _install_engine(monkeypatch)
    with pytest.raises(LookupError, match="does not exist"):
        workflow.create_correction(4, 7, correction_notes="fix", corrected_quantity_raw="5")
    fake.connection.reject["RejectStatus"] = "RESOLVED"
    with pytest.raises(ValueError, match="INVESTIGATING"):
        workflow.create_correction(3, 7, correction_notes="fix", corrected_quantity_raw="5")


def test_create_rejects_notes_and_unsupported_or_empty_values(monkeypatch):
    fake = _install_engine(monkeypatch)
    with pytest.raises(ValueError, match="CorrectionNotes"):
        workflow.create_correction(3, 7, correction_notes="  ", corrected_quantity_raw="5")
    with pytest.raises(ValueError, match="Unsupported"):
        workflow.create_correction(3, 7, correction_notes="fix", quantity=5)
    with pytest.raises(ValueError, match="At least one"):
        workflow.create_correction(3, 7, correction_notes="fix")
    assert fake.commits == 0


def test_create_rejects_existing_active_correction(monkeypatch):
    fake = _install_engine(
        monkeypatch,
        status="INVESTIGATING",
        correction_rows=[_correction()],
    )
    with pytest.raises(ValueError, match="active"):
        workflow.create_correction(3, 7, correction_notes="new", corrected_quantity_raw="6")
    assert fake.connection.writes == 0


def test_update_draft_and_reject_update_after_approval(monkeypatch):
    fake = _install_engine(
        monkeypatch,
        status="INVESTIGATING",
        correction_rows=[_correction()],
    )
    assert workflow.update_draft_correction(31, correction_notes="updated", corrected_quantity_raw="6") == 31
    assert fake.connection.corrections[0]["CorrectedQuantityRaw"] == "6"
    fake.connection.corrections[0]["CorrectionStatus"] = "APPROVED"
    with pytest.raises(ValueError, match="Only DRAFT"):
        workflow.update_draft_correction(31, correction_notes="no")

    fake.connection.corrections[0]["CorrectionStatus"] = "DRAFT"
    fake.connection.reject["RejectStatus"] = "IGNORED"
    with pytest.raises(ValueError, match="INVESTIGATING"):
        workflow.update_draft_correction(31, correction_notes="no")


def test_update_conflict_rolls_back(monkeypatch):
    fake = _install_engine(
        monkeypatch,
        status="INVESTIGATING",
        correction_rows=[_correction()],
        conflict_update=True,
    )
    with pytest.raises(RuntimeError, match="conflicted"):
        workflow.update_draft_correction(31, correction_notes="updated")
    assert fake.rollbacks == 1


def test_update_rejects_explicit_empty_notes(monkeypatch):
    fake = _install_engine(
        monkeypatch,
        status="INVESTIGATING",
        correction_rows=[_correction()],
    )
    with pytest.raises(ValueError, match="CorrectionNotes"):
        workflow.update_draft_correction(31, correction_notes=None)
    assert fake.connection.writes == 0


def test_cancel_draft_and_reject_cancel_after_approval(monkeypatch):
    fake = _install_engine(
        monkeypatch,
        status="INVESTIGATING",
        correction_rows=[_correction()],
    )
    assert workflow.cancel_draft_correction(31) == 31
    assert fake.connection.corrections[0]["CorrectionStatus"] == "CANCELLED"
    fake.connection.corrections[0]["CorrectionStatus"] = "APPROVED"
    with pytest.raises(ValueError, match="Only DRAFT"):
        workflow.cancel_draft_correction(31)


def test_cancel_conflict_rolls_back(monkeypatch):
    fake = _install_engine(
        monkeypatch,
        status="INVESTIGATING",
        correction_rows=[_correction()],
        conflict_update=True,
    )
    with pytest.raises(RuntimeError, match="conflicted"):
        workflow.cancel_draft_correction(31)
    assert fake.rollbacks == 1


def test_cancel_can_close_malformed_draft_without_changing_ownership(monkeypatch):
    correction = _correction(RawRecordID=8)
    fake = _install_engine(
        monkeypatch,
        status="INVESTIGATING",
        correction_rows=[correction],
    )
    assert workflow.cancel_draft_correction(31) == 31
    assert fake.connection.corrections[0]["RawRecordID"] == 8
    assert fake.connection.corrections[0]["CorrectionStatus"] == "CANCELLED"


def test_approve_valid_correction_records_operator_and_utc(monkeypatch, capsys):
    fake = _install_engine(
        monkeypatch,
        status="INVESTIGATING",
        correction_rows=[_correction()],
    )
    monkeypatch.setenv("TEST_OPERATOR_ID", "test-operator")
    assert workflow.approve_correction(31) == 31
    row = fake.connection.corrections[0]
    assert row["CorrectionStatus"] == "APPROVED"
    assert row["ApprovedBy"] == "test-operator"
    assert row["ApprovedAt"] is not None
    approval_sql, params = next(
        (sql, params) for sql, params in fake.connection.executed
        if "SET CorrectionStatus = 'APPROVED'" in sql
    )
    assert "SYSUTCDATETIME()" in approval_sql
    assert params["approved_by"] == "test-operator"
    assert "test-operator" not in capsys.readouterr().out
    assert fake.connection.approval_temp_events == [
        "drop", "create", "insert", "query", "drop"
    ]
    assert fake.connection.approval_temp_table_exists is False


def test_approve_rejects_already_approved_and_multiple_approved(monkeypatch):
    approved = _correction(CorrectionStatus="APPROVED", ApprovedBy="old", ApprovedAt=datetime(2026, 1, 1))
    fake = _install_engine(
        monkeypatch,
        status="INVESTIGATING",
        correction_rows=[approved],
    )
    monkeypatch.setenv("TEST_OPERATOR_ID", "operator")
    with pytest.raises(ValueError, match="Only DRAFT"):
        workflow.approve_correction(31)

    target = _correction()
    other = _correction(CorrectionID=32, CorrectionStatus="APPROVED", ApprovedBy="old", ApprovedAt=datetime(2026, 1, 1))
    fake = _install_engine(
        monkeypatch,
        status="INVESTIGATING",
        correction_rows=[target, other],
    )
    with pytest.raises(ValueError, match="exactly one active"):
        workflow.approve_correction(31)


def test_approve_rejects_correction_raw_record_mismatch(monkeypatch):
    fake = _install_engine(
        monkeypatch,
        status="INVESTIGATING",
        correction_rows=[_correction(RawRecordID=8)],
    )
    monkeypatch.setenv("TEST_OPERATOR_ID", "operator")
    with pytest.raises(ValueError, match="RawRecordID"):
        workflow.approve_correction(31)
    assert fake.connection.corrections[0]["CorrectionStatus"] == "DRAFT"


@pytest.mark.parametrize(
    "engine_kwargs,match",
    [
        ({"candidate_valid": False}, "validation rules"),
        ({"candidate_valid": False, "candidate_invalid_negative_price": True}, "DQ011"),
        ({"candidate_in_fact": True}, "existing TEST Fact"),
        ({"unknown_count": 0}, "UNKNOWN customer"),
    ],
)
def test_approve_rejects_invalid_corrected_candidate(monkeypatch, engine_kwargs, match):
    fake = _install_engine(
        monkeypatch,
        status="INVESTIGATING",
        correction_rows=[_correction()],
        **engine_kwargs,
    )
    monkeypatch.setenv("TEST_OPERATOR_ID", "operator")
    with pytest.raises(ValueError, match=match):
        workflow.approve_correction(31)
    assert fake.connection.corrections[0]["CorrectionStatus"] == "DRAFT"
    assert fake.connection.approval_temp_table_exists is False
    assert fake.connection.approval_temp_events[-1] == "drop"
    assert fake.rollbacks == 1


@pytest.mark.parametrize(
    "from_status,to_status",
    [("NEW", "INVESTIGATING"), ("NEW", "IGNORED"),
     ("INVESTIGATING", "IGNORED")],
)
def test_supported_non_ready_transitions(monkeypatch, from_status, to_status):
    fake = _install_engine(monkeypatch, status=from_status)
    assert workflow.transition_reject_status(3, expected_status=from_status, target_status=to_status) == to_status
    assert fake.connection.reject["RejectStatus"] == to_status


@pytest.mark.parametrize("from_status,to_status", [
    ("NEW", "READY_FOR_REPROCESS"),
    ("NEW", "RESOLVED"),
    ("INVESTIGATING", "RESOLVED"),
    ("READY_FOR_REPROCESS", "RESOLVED"),
    ("IGNORED", "INVESTIGATING"),
])
def test_transition_matrix_rejects_unsupported_and_resolved(monkeypatch, from_status, to_status):
    fake = _install_engine(monkeypatch, status=from_status)
    with pytest.raises(ValueError, match="Unsupported"):
        workflow.transition_reject_status(3, expected_status=from_status, target_status=to_status)
    assert fake.connection.writes == 0


def test_ready_requires_exact_approved_correction_and_matching_raw_id(monkeypatch):
    fake = _install_engine(monkeypatch, status="INVESTIGATING")
    with pytest.raises(ValueError, match="exactly one approved"):
        workflow.transition_reject_status(3, expected_status="INVESTIGATING", target_status="READY_FOR_REPROCESS")

    correction = _correction(CorrectionStatus="APPROVED", ApprovedBy="operator", ApprovedAt=datetime(2026, 1, 1), RawRecordID=8)
    fake = _install_engine(monkeypatch, status="INVESTIGATING", correction_rows=[correction])
    with pytest.raises(ValueError, match="RawRecordID"):
        workflow.transition_reject_status(3, expected_status="INVESTIGATING", target_status="READY_FOR_REPROCESS")

    for changes, message in (
        ({"ApprovedBy": "  "}, "ApprovedBy"),
        ({"ApprovedAt": None}, "ApprovedAt"),
    ):
        correction = _correction(
            CorrectionStatus="APPROVED",
            ApprovedBy="operator",
            ApprovedAt=datetime(2026, 1, 1),
        )
        correction.update(changes)
        _install_engine(monkeypatch, status="INVESTIGATING", correction_rows=[correction])
        with pytest.raises(ValueError, match=message):
            workflow.transition_reject_status(3, expected_status="INVESTIGATING", target_status="READY_FOR_REPROCESS")

    first = _correction(CorrectionStatus="APPROVED", ApprovedBy="operator", ApprovedAt=datetime(2026, 1, 1))
    second = _correction(CorrectionID=32, CorrectionStatus="APPROVED", ApprovedBy="operator", ApprovedAt=datetime(2026, 1, 1))
    _install_engine(monkeypatch, status="INVESTIGATING", correction_rows=[first, second])
    with pytest.raises(ValueError, match="exactly one approved"):
        workflow.transition_reject_status(3, expected_status="INVESTIGATING", target_status="READY_FOR_REPROCESS")


def test_ignored_transition_rejects_active_correction(monkeypatch):
    fake = _install_engine(monkeypatch, correction_rows=[_correction()])
    with pytest.raises(ValueError, match="active correction"):
        workflow.transition_reject_status(3, expected_status="NEW", target_status="IGNORED")
    assert fake.connection.reject["RejectStatus"] == "NEW"


def test_ready_accepts_valid_approval_and_conditional_update_conflict_rolls_back(monkeypatch):
    correction = _correction(CorrectionStatus="APPROVED", ApprovedBy="operator", ApprovedAt=datetime(2026, 1, 1))
    fake = _install_engine(monkeypatch, status="INVESTIGATING", correction_rows=[correction])
    assert workflow.transition_reject_status(3, expected_status="INVESTIGATING", target_status="READY_FOR_REPROCESS") == "READY_FOR_REPROCESS"
    assert fake.connection.reject["RejectStatus"] == "READY_FOR_REPROCESS"

    fake = _install_engine(monkeypatch, status="NEW", conflict_update=True)
    with pytest.raises(RuntimeError, match="conflicted"):
        workflow.transition_reject_status(3, expected_status="NEW", target_status="INVESTIGATING")
    assert fake.rollbacks == 1
    assert fake.connection.reject["RejectStatus"] == "NEW"


def test_getters_are_read_only_and_do_not_return_operator_identity(monkeypatch):
    correction = _correction(CorrectionStatus="APPROVED", ApprovedBy="private-operator", ApprovedAt=datetime(2026, 1, 1))
    fake = _install_engine(monkeypatch, correction_rows=[correction])
    reject = workflow.get_reject_status(3)
    status = workflow.get_correction_status(31)
    lifecycle = workflow.get_reject_lifecycle(3)
    assert reject["RejectStatus"] == "NEW"
    assert status["HasApprovalIdentity"] is True
    assert "ApprovedBy" not in status
    assert lifecycle["corrections"][0]["HasApprovalIdentity"] is True
    assert all("SELECT" in sql.upper() for sql, _ in fake.connection.executed)
    assert fake.connection.writes == 0


def test_approval_and_reprocessor_share_candidate_validation_rules():
    shared_approval_sql = workflow.candidate_classification_select("#ApprovalCandidate")
    shared_reprocess_sql = candidate_classification_select("#ReprocessCandidates")
    assert "TRY_CONVERT(INT, C.QuantityRaw)" in shared_approval_sql
    assert "TRY_CONVERT(INT, C.QuantityRaw)" in shared_reprocess_sql
    assert "dw_test.DimDate" in shared_approval_sql
    assert "dw_test.DimProductService" in shared_approval_sql
    assert "dw_test.DimCustomer" in shared_approval_sql
    assert "dw_test.DimCountry" in shared_approval_sql
    assert "AlreadyInFact" in shared_approval_sql
    assert "InvalidNegativePrice" in shared_approval_sql
    assert "TRY_CONVERT(DECIMAL(18,4), C.PriceRaw) < 0" in shared_approval_sql
    assert shared_reprocess_sql in reprocessor.CLASSIFY_CANDIDATES_SQL
    assert reprocessor.UNKNOWN_CUSTOMER_SQL == UNKNOWN_CUSTOMER_SQL

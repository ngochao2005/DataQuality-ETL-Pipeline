from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
import os
import subprocess
import sys
from pathlib import Path

import pytest

from src import reprocess_rejected_records as reprocessor


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_reject_ids_are_explicit_sorted_and_unique():
    assert reprocessor._normalize_reject_ids([7, 3]) == (3, 7)


@pytest.mark.parametrize(
    "reject_ids",
    [None, [], [True], [1, False], [1.0], ["3"], [0], [-1], [3, 3], "3"],
)
def test_invalid_reject_id_inputs_are_rejected(reject_ids):
    with pytest.raises(ValueError):
        reprocessor._normalize_reject_ids(reject_ids)


def test_explicit_etl_run_id_is_validated_and_normalized():
    run_id = "E67A1B94-C92B-425B-AEF7-8CF6D7EEFCF8"
    assert reprocessor._normalize_etl_run_id(run_id) == run_id.lower()


def test_invalid_etl_run_id_is_rejected_before_database_access():
    with pytest.raises(ValueError, match="valid UUID"):
        reprocessor._normalize_etl_run_id("not-a-uuid")


def test_reject_validation_fails_for_missing_or_non_ready_id():
    with pytest.raises(ValueError, match="do not exist"):
        reprocessor._validate_reject_rows(
            (3, 7),
            [
                {
                    "RequestedRejectRecordID": 3,
                    "RejectRecordID": 3,
                    "RawRecordID": 7,
                    "RejectStatus": "READY_FOR_REPROCESS",
                    "DuplicateDetectionComplete": 1,
                    "IsDuplicateExcess": 0,
                    "DuplicateExcessCount": 0,
                    "DuplicateInventoryCount": 0,
                    "InvalidDuplicateInventoryCount": 0,
                },
                {
                    "RequestedRejectRecordID": 7,
                    "RejectRecordID": None,
                    "RawRecordID": None,
                    "RejectStatus": None,
                    "DuplicateDetectionComplete": 0,
                    "IsDuplicateExcess": 0,
                    "DuplicateExcessCount": None,
                    "DuplicateInventoryCount": 0,
                    "InvalidDuplicateInventoryCount": 0,
                },
            ],
        )

    with pytest.raises(ValueError, match="READY_FOR_REPROCESS"):
        reprocessor._validate_reject_rows(
            (3,),
            [
                {
                    "RequestedRejectRecordID": 3,
                    "RejectRecordID": 3,
                    "RawRecordID": 7,
                    "RejectStatus": "NEW",
                    "DuplicateDetectionComplete": 1,
                    "IsDuplicateExcess": 0,
                    "DuplicateExcessCount": 0,
                    "DuplicateInventoryCount": 0,
                    "InvalidDuplicateInventoryCount": 0,
                }
            ],
        )


@pytest.mark.parametrize(
    ("detection_complete", "is_duplicate_excess", "message"),
    [
        (0, 0, "Duplicate detection must complete"),
        (1, 1, "Duplicate excess RawRecordIDs cannot be reprocessed"),
    ],
)
def test_reprocess_reject_validation_fails_closed_for_duplicate_state(
    detection_complete, is_duplicate_excess, message
):
    with pytest.raises(ValueError, match=message):
        reprocessor._validate_reject_rows(
            (3,),
            [
                {
                    "RequestedRejectRecordID": 3,
                    "RejectRecordID": 3,
                    "RawRecordID": 7,
                    "RejectStatus": "READY_FOR_REPROCESS",
                    "DuplicateDetectionComplete": detection_complete,
                    "IsDuplicateExcess": is_duplicate_excess,
                    "DuplicateExcessCount": 0,
                    "DuplicateInventoryCount": 0,
                    "InvalidDuplicateInventoryCount": 0,
                }
            ],
        )


def _approved_correction(**changes):
    row = {
        "RejectRecordID": 3,
        "RejectRawRecordID": 7,
        "CorrectionID": 19,
        "CorrectionRawRecordID": 7,
        "ApprovedBy": "test-approver",
        "ApprovedAt": datetime(2026, 1, 1),
    }
    row.update(changes)
    return row


def test_correction_must_belong_to_reject():
    with pytest.raises(ValueError, match="does not match"):
        reprocessor._validate_correction_rows(
            (3,), [_approved_correction(CorrectionRawRecordID=8)]
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"ApprovedBy": None},
        {"ApprovedBy": "  "},
        {"ApprovedAt": None},
    ],
)
def test_correction_requires_approval_metadata(changes):
    with pytest.raises(ValueError, match="Approved"):
        reprocessor._validate_correction_rows((3,), [_approved_correction(**changes)])


def test_correction_requires_exactly_one_approved_row():
    with pytest.raises(ValueError, match="exactly one"):
        reprocessor._validate_correction_rows((3,), [])
    with pytest.raises(ValueError, match="exactly one"):
        reprocessor._validate_correction_rows(
            (3,),
            [
                _approved_correction(CorrectionID=19),
                _approved_correction(CorrectionID=20),
            ],
        )


def test_existing_or_mismatched_fact_fails_verification():
    expected = [
        {
            "RawRecordID": 7,
            "InvoiceDate": datetime(2026, 1, 7, 11),
            "Quantity": 5,
            "UnitPrice": Decimal("10.5000"),
            "DateKey": 20260107,
            "ProductKey": 1,
            "CustomerKey": 648,
            "CountryKey": 24,
        }
    ]
    existing = [
        {
            **expected[0],
            "ETLRunID": "00000000-0000-0000-0000-000000000001",
        }
    ]
    with pytest.raises(RuntimeError, match="ETLRunID"):
        reprocessor._validate_fact_rows(
            (3,), expected, existing, "00000000-0000-0000-0000-000000000002"
        )


def test_fact_verification_requires_exactly_one_matching_row():
    expected = [
        {
            "RawRecordID": 7,
            "InvoiceDate": datetime(2026, 1, 7, 11),
            "Quantity": 5,
            "UnitPrice": Decimal("10.5000"),
            "DateKey": 20260107,
            "ProductKey": 1,
            "CustomerKey": 648,
            "CountryKey": 24,
        }
    ]
    run_id = "00000000-0000-0000-0000-000000000007"
    fact = {**expected[0], "ETLRunID": run_id}
    reprocessor._validate_fact_rows((3,), expected, [fact], run_id)

    with pytest.raises(RuntimeError, match="does not match"):
        reprocessor._validate_fact_rows(
            (3,), expected, [{**fact, "Quantity": 6}], run_id
        )
    with pytest.raises(RuntimeError, match="exactly one"):
        reprocessor._validate_fact_rows((3,), expected, [fact, fact], run_id)


def test_candidate_sql_has_explicit_scope_and_no_all_ready_fallback():
    assert "CREATE TABLE #RequestedRejects" in reprocessor.CREATE_REQUESTED_IDS_SQL
    assert "FROM #RequestedRejects AS Q" in reprocessor.CREATE_CANDIDATES_SQL
    assert "#SelectedCorrections" in reprocessor.CREATE_CANDIDATES_SQL
    assert "WHERE R.RejectStatus = 'READY_FOR_REPROCESS'" in reprocessor.CREATE_CANDIDATES_SQL
    assert "C.RawRecordID = R.RawRecordID" in reprocessor.CREATE_CANDIDATES_SQL
    assert "ApprovedAt IS NOT NULL" in reprocessor.CREATE_CANDIDATES_SQL
    assert "UPDLOCK, HOLDLOCK" in reprocessor.CREATE_CANDIDATES_SQL


def test_reprocessing_validation_checks_original_source_run_duplicate_state():
    sql = reprocessor.VALIDATE_REJECTS_SQL.upper()
    assert "LEFT JOIN STAGING_TEST.RAWRETAILTRANSACTIONS AS S" in sql
    assert "DQ.ETLRUNID = S.ETLRUNID" in sql
    assert "DQ.RULECODE = 'DQ012'" in sql
    assert "D.ETLRUNID = S.ETLRUNID" in sql
    assert "D.RAWRECORDID = S.RAWRECORDID" in sql
    assert "DQ.FAILEDRECORDS AS DUPLICATEEXCESSCOUNT" in sql
    assert "INVALIDDUPLICATEINVENTORYCOUNT" in sql


def test_reprocessing_uses_shared_negative_price_rejection_rule():
    assert "InvalidNegativePrice" in reprocessor.CLASSIFY_CANDIDATES_SQL
    assert "corrected PriceRaw must be zero or greater" in __import__(
        "inspect"
    ).getsource(reprocessor.reprocess_rejected_records)


class _FakeResult:
    def __init__(self, rows=None, scalar=None):
        self._rows = rows or []
        self._scalar = scalar

    def mappings(self):
        return self

    def all(self):
        return self._rows

    def one(self):
        return self._rows[0]

    def scalar_one(self):
        return self._scalar


class _FakeConnection:
    def __init__(
        self,
        fail_fact_insert=False,
        already_in_fact=False,
        duplicate_detection_complete=1,
        is_duplicate_excess=0,
    ):
        self.fail_fact_insert = fail_fact_insert
        self.already_in_fact = already_in_fact
        self.duplicate_detection_complete = duplicate_detection_complete
        self.is_duplicate_excess = is_duplicate_excess
        self.requested_ids = []
        self.executed_sql = []
        self.resolved_ids = []
        self.applied_correction_ids = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.executed_sql.append(sql)
        if "INSERT INTO #RequestedRejects" in sql:
            self.requested_ids = [item["reject_id"] for item in params]
            return _FakeResult()
        if "SELECT COUNT_BIG(*) FROM etl_test.ETLExecutionLog" in sql:
            return _FakeResult(scalar=1)
        if "SELECT\n    Q.RejectRecordID AS RequestedRejectRecordID" in sql:
            return _FakeResult(
                [
                    {
                        "RequestedRejectRecordID": reject_id,
                        "RejectRecordID": reject_id,
                        "RawRecordID": reject_id + 4,
                        "RejectStatus": "READY_FOR_REPROCESS",
                        "DuplicateDetectionComplete": self.duplicate_detection_complete,
                        "IsDuplicateExcess": self.is_duplicate_excess,
                        "DuplicateExcessCount": int(self.is_duplicate_excess),
                        "DuplicateInventoryCount": int(self.is_duplicate_excess),
                        "InvalidDuplicateInventoryCount": 0,
                    }
                    for reject_id in self.requested_ids
                ]
            )
        if "C.CorrectionID," in sql and "CorrectionRawRecordID" in sql:
            return _FakeResult(
                [
                    _approved_correction(
                        RejectRecordID=reject_id,
                        RejectRawRecordID=reject_id + 4,
                        CorrectionID=reject_id + 100,
                        CorrectionRawRecordID=reject_id + 4,
                    )
                    for reject_id in self.requested_ids
                ]
            )
        if "SELECT COUNT_BIG(*) FROM #ReprocessCandidates" in sql:
            return _FakeResult(scalar=len(self.requested_ids))
        if "AS TotalRecords" in sql:
            return _FakeResult(
                [
                    {
                        "TotalRecords": len(self.requested_ids),
                        "ValidRecords": len(self.requested_ids),
                        "InvalidRecords": 0,
                        "AlreadyInFact": int(self.already_in_fact),
                    }
                ]
            )
        if "FROM dw_test.DimCustomer" in sql and "IsUnknown = 1" in sql:
            return _FakeResult(scalar=1)
        if "ParsedInvoiceDate AS InvoiceDate" in sql:
            return _FakeResult(
                [
                    {
                        "RawRecordID": reject_id + 4,
                        "InvoiceDate": datetime(2026, 1, 7, 11),
                        "Quantity": 5,
                        "UnitPrice": Decimal("10.5000"),
                        "DateKey": 20260107,
                        "ProductKey": 1,
                        "CustomerKey": 648,
                        "CountryKey": 24,
                    }
                    for reject_id in self.requested_ids
                ]
            )
        if "INSERT INTO dw_test.FactRetailTransactions" in sql:
            if self.fail_fact_insert:
                raise RuntimeError("synthetic fact insertion failure")
            return _FakeResult()
        if "FROM dw_test.FactRetailTransactions AS F" in sql:
            return _FakeResult(
                [
                    {
                        "RawRecordID": reject_id + 4,
                        "ETLRunID": params_for_run_id(self.executed_sql),
                        "Quantity": 5,
                        "InvoiceDate": datetime(2026, 1, 7, 11),
                        "UnitPrice": Decimal("10.5000"),
                        "DateKey": 20260107,
                        "ProductKey": 1,
                        "CustomerKey": 648,
                        "CountryKey": 24,
                    }
                    for reject_id in self.requested_ids
                ]
            )
        if "UPDATE R\n                SET RejectStatus" in sql:
            self.resolved_ids = list(self.requested_ids)
            return _FakeResult([{"RejectRecordID": i} for i in self.resolved_ids])
        if "UPDATE C\n                SET CorrectionStatus" in sql:
            self.applied_correction_ids = [i + 100 for i in self.requested_ids]
            return _FakeResult(
                [{"CorrectionID": i} for i in self.applied_correction_ids]
            )
        if "RunStatus = 'SUCCESS'" in sql:
            return _FakeResult([{"ETLRunID": "00000000-0000-0000-0000-000000000007"}])
        return _FakeResult()


def params_for_run_id(executed_sql):
    # The fake models one candidate run; production values are compared against
    # the run ID supplied to the API by the actual database query.
    return "00000000-0000-0000-0000-000000000007"


class _FakeEngine:
    def __init__(
        self,
        fail_fact_insert=False,
        already_in_fact=False,
        duplicate_detection_complete=1,
        is_duplicate_excess=0,
    ):
        self.connection = _FakeConnection(
            fail_fact_insert=fail_fact_insert,
            already_in_fact=already_in_fact,
            duplicate_detection_complete=duplicate_detection_complete,
            is_duplicate_excess=is_duplicate_excess,
        )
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


def test_selected_id_is_only_id_processed_and_explicit_uuid_is_supported(monkeypatch):
    fake_engine = _FakeEngine()
    monkeypatch.setattr(reprocessor, "engine", fake_engine)
    run_id = "00000000-0000-0000-0000-000000000007"

    result = reprocessor.reprocess_rejected_records(
        etl_run_id=run_id,
        reject_record_ids=[3],
    )

    assert result["reject_record_ids"] == (3,)
    assert result["loaded_count"] == 1
    assert fake_engine.connection.resolved_ids == [3]
    assert fake_engine.connection.applied_correction_ids == [103]
    assert fake_engine.commits == 2
    candidate_sql = next(
        sql for sql in fake_engine.connection.executed_sql
        if "INTO #ReprocessCandidates" in sql
    )
    assert "#RequestedRejects" in candidate_sql


def test_missing_ids_fail_before_opening_transaction(monkeypatch):
    fake_engine = _FakeEngine()
    monkeypatch.setattr(reprocessor, "engine", fake_engine)
    with pytest.raises(ValueError, match="required"):
        reprocessor.reprocess_rejected_records(reject_record_ids=None)
    assert fake_engine.commits == 0
    assert fake_engine.rollbacks == 0


def test_existing_fact_conflict_does_not_resolve_reject(monkeypatch):
    fake_engine = _FakeEngine(already_in_fact=True)
    monkeypatch.setattr(reprocessor, "engine", fake_engine)

    with pytest.raises(RuntimeError, match="Fact conflict"):
        reprocessor.reprocess_rejected_records(
            etl_run_id="00000000-0000-0000-0000-000000000007",
            reject_record_ids=[3],
        )

    assert fake_engine.connection.resolved_ids == []
    assert fake_engine.connection.applied_correction_ids == []
    assert not any(
        "INSERT INTO dw_test.FactRetailTransactions" in sql
        for sql in fake_engine.connection.executed_sql
    )


def test_duplicate_excess_reject_is_not_reprocessed_into_fact(monkeypatch):
    fake_engine = _FakeEngine(is_duplicate_excess=1)
    monkeypatch.setattr(reprocessor, "engine", fake_engine)

    with pytest.raises(ValueError, match="Duplicate excess RawRecordIDs"):
        reprocessor.reprocess_rejected_records(
            etl_run_id="00000000-0000-0000-0000-000000000007",
            reject_record_ids=[3],
        )

    assert not any(
        "INSERT INTO dw_test.FactRetailTransactions" in sql
        for sql in fake_engine.connection.executed_sql
    )
    assert fake_engine.connection.resolved_ids == []


def test_reprocessing_without_source_duplicate_detection_is_blocked(monkeypatch):
    fake_engine = _FakeEngine(duplicate_detection_complete=0)
    monkeypatch.setattr(reprocessor, "engine", fake_engine)

    with pytest.raises(ValueError, match="Duplicate detection must complete"):
        reprocessor.reprocess_rejected_records(
            etl_run_id="00000000-0000-0000-0000-000000000007",
            reject_record_ids=[3],
        )

    assert not any(
        "INSERT INTO dw_test.FactRetailTransactions" in sql
        for sql in fake_engine.connection.executed_sql
    )


def test_fact_insert_failure_rolls_back_business_transaction(monkeypatch):
    fake_engine = _FakeEngine(fail_fact_insert=True)
    monkeypatch.setattr(reprocessor, "engine", fake_engine)

    with pytest.raises(RuntimeError, match="synthetic fact insertion failure"):
        reprocessor.reprocess_rejected_records(
            etl_run_id="00000000-0000-0000-0000-000000000007",
            reject_record_ids=[3],
        )

    assert fake_engine.rollbacks == 1
    assert fake_engine.connection.resolved_ids == []
    assert fake_engine.connection.applied_correction_ids == []


def test_production_environment_cannot_import_reprocessor():
    env = os.environ.copy()
    env["PIPELINE_ENV"] = "PRODUCTION"
    env["ALLOW_PRODUCTION"] = "YES"
    result = subprocess.run(
        [sys.executable, "-c", "import src.reprocess_rejected_records"],
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "Rejected-record reprocessing is TEST-only" in result.stderr

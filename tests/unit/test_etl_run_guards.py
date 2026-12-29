from __future__ import annotations

from contextlib import contextmanager

import pytest

from src import (
    detect_business_exceptions,
    detect_duplicates,
    load_dimensions_incremental,
    load_fact_incremental,
    validate_data_quality,
    validate_data_quality_warnings,
)


class _GuardResult:
    def __init__(self, run_status):
        self.run_status = run_status

    def scalar_one(self):
        return int(self.run_status == "RUNNING")

    def scalar_one_or_none(self):
        return self.run_status


class _GuardConnection:
    def __init__(self, run_status):
        self.run_status = run_status
        self.statements = []

    def execute(self, statement, params=None):
        self.statements.append(str(statement))
        return _GuardResult(self.run_status)


class _GuardEngine:
    def __init__(self, run_status):
        self.connection = _GuardConnection(run_status)

    @contextmanager
    def begin(self):
        yield self.connection


_RUN_SCOPED_STEPS = [
    (validate_data_quality, "run_validation"),
    (validate_data_quality_warnings, "run_warning_validation"),
    (detect_duplicates, "run_duplicate_detection"),
    (detect_business_exceptions, "run_business_exception_detection"),
    (load_dimensions_incremental, "load_dimensions_incremental"),
    (load_fact_incremental, "load_incremental_fact"),
]


@pytest.mark.parametrize("run_status", [
    "SUCCESS",
    "PARTIAL_SUCCESS",
    "FAILED",
    "UNKNOWN",
    None,
])
@pytest.mark.parametrize("module,function_name", _RUN_SCOPED_STEPS)
def test_finalized_or_unknown_run_is_rejected_before_step_writes(
    monkeypatch,
    module,
    function_name,
    run_status,
):
    fake_engine = _GuardEngine(run_status)
    monkeypatch.setattr(module, "engine", fake_engine)

    run_id = "00000000-0000-0000-0000-000000000001"
    with pytest.raises(ValueError, match="RUNNING status"):
        getattr(module, function_name)(run_id)

    assert len(fake_engine.connection.statements) == 1
    status_query = fake_engine.connection.statements[0].upper()
    assert "ETLEXECUTIONLOG" in status_query
    assert "UPDLOCK, HOLDLOCK" in status_query
    if module is load_fact_incremental:
        assert "SELECT RUNSTATUS" in status_query
    else:
        assert "RUNSTATUS = 'RUNNING'" in status_query
    assert "INSERT INTO" not in status_query
    assert "UPDATE " not in status_query
    assert "DELETE FROM" not in status_query

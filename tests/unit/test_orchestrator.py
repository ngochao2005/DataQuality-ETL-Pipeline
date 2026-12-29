
from contextlib import ExitStack
from unittest.mock import MagicMock, patch

import pytest

from src import orchestrator


# ============================================================
# FIXTURES AND HELPERS
# ============================================================

@pytest.fixture
def pipeline_mocks():
    """Mock every external pipeline dependency."""

    targets = [
        "create_etl_run",
        "finalize_etl_run",
        "run_ingestion",
        "run_validation",
        "run_warning_validation",
        "run_duplicate_detection",
        "run_business_exception_detection",
        "load_dimensions_incremental",
        "load_incremental_fact",
    ]

    mocks = {}

    with ExitStack() as stack:
        stack.enter_context(
            patch.object(orchestrator, "PIPELINE_ENV", "TEST")
        )
        stack.enter_context(
            patch.object(
                orchestrator,
                "uuid4",
                return_value="test-etl-run-id",
            )
        )

        for target in targets:
            mocks[target] = stack.enter_context(
                patch.object(orchestrator, target)
            )

        # Default successful ingestion result.
        mocks["run_ingestion"].return_value = {
            "etl_run_id": "test-etl-run-id",
            "environment": "TEST",
            "discovered": 1,
            "successful": 1,
            "skipped": 0,
            "failed": 0,
            "source_count": 10,
            "loaded_count": 10,
            "file_results": [],
        }

        # Default successful processing results.
        mocks["run_validation"].return_value = {
            "status": "SUCCESS",
            "total_records": 10,
            "total_violations": 0,
            "rejected_records": 0,
        }

        mocks["run_warning_validation"].return_value = {
            "status": "SUCCESS",
            "total_missing_values": 0,
        }

        mocks["run_duplicate_detection"].return_value = {
            "status": "SUCCESS",
            "duplicate_groups": 0,
            "duplicate_excess_records": 0,
        }

        mocks["run_business_exception_detection"].return_value = {
            "status": "SUCCESS",
            "total_exception_records_across_rules": 0,
        }

        mocks["load_dimensions_incremental"].return_value = {
            "status": "SUCCESS",
            "dimensions": {},
        }

        mocks["load_incremental_fact"].return_value = {
            "status": "SUCCESS",
            "candidate_count": 10,
            "loaded_count": 10,
            "rejected_count": 0,
        }

        yield mocks


def set_ingestion_result(
    mocks,
    *,
    discovered=1,
    successful=1,
    skipped=0,
    failed=0,
    source_count=10,
    loaded_count=10,
):
    mocks["run_ingestion"].return_value = {
        "etl_run_id": "test-etl-run-id",
        "environment": "TEST",
        "discovered": discovered,
        "successful": successful,
        "skipped": skipped,
        "failed": failed,
        "source_count": source_count,
        "loaded_count": loaded_count,
        "file_results": [],
    }


def assert_finalized(mocks, expected_status):
    mocks["finalize_etl_run"].assert_called_once()

    kwargs = mocks["finalize_etl_run"].call_args.kwargs

    assert kwargs["etl_run_id"] == "test-etl-run-id"
    assert kwargs["status"] == expected_status


# ============================================================
# ENVIRONMENT GUARD
# ============================================================

def test_pipeline_runs_configured_production_environment(pipeline_mocks):
    with patch.object(orchestrator, "PIPELINE_ENV", "PRODUCTION"):
        result = orchestrator.run_pipeline()

    assert result["environment"] == "PRODUCTION"
    assert result["status"] == "SUCCESS"
    assert result["outcome"] == "COMPLETED"
    pipeline_mocks["create_etl_run"].assert_called_once()
    pipeline_mocks["run_ingestion"].assert_called_once_with(
        "test-etl-run-id"
    )
    assert_finalized(pipeline_mocks, "SUCCESS")


# ============================================================
# ETL RUN LIFECYCLE
# ============================================================

def test_create_etl_run_inserts_running_record():
    connection = MagicMock()
    transaction = MagicMock()
    transaction.__enter__.return_value = connection
    transaction.__exit__.return_value = False

    with patch.object(
        orchestrator.engine,
        "begin",
        return_value=transaction,
    ):
        orchestrator.create_etl_run("test-run-id")

    connection.execute.assert_called_once()

    query, params = connection.execute.call_args.args

    assert "INSERT INTO" in str(query)
    assert "RUNNING" in str(query)
    assert params["etl_run_id"] == "test-run-id"
    assert params["pipeline_name"] == orchestrator.PIPELINE_NAME


@pytest.mark.parametrize(
    "status",
    ["SUCCESS", "PARTIAL_SUCCESS", "FAILED"],
)
def test_finalize_etl_run_updates_valid_status(status):
    connection = MagicMock()
    connection.execute.return_value.rowcount = 1

    transaction = MagicMock()
    transaction.__enter__.return_value = connection
    transaction.__exit__.return_value = False

    with patch.object(
        orchestrator.engine,
        "begin",
        return_value=transaction,
    ):
        orchestrator.finalize_etl_run(
            etl_run_id="test-run-id",
            status=status,
            source_count=100,
            loaded_count=90,
            rejected_count=10,
            error_message="Test message",
        )

    connection.execute.assert_called_once()

    query, params = connection.execute.call_args.args

    assert "UPDATE" in str(query)
    assert "RUNNING" in str(query)
    assert params["etl_run_id"] == "test-run-id"
    assert params["status"] == status
    assert params["source_count"] == 100
    assert params["loaded_count"] == 90
    assert params["rejected_count"] == 10
    assert params["error_message"] == "Test message"


def test_finalize_etl_run_rejects_invalid_status():
    with pytest.raises(ValueError, match="Invalid ETL status"):
        orchestrator.finalize_etl_run(
            etl_run_id="test-run-id",
            status="UNKNOWN",
        )


def test_finalize_etl_run_raises_when_no_running_record_updated():
    connection = MagicMock()
    connection.execute.return_value.rowcount = 0

    transaction = MagicMock()
    transaction.__enter__.return_value = connection
    transaction.__exit__.return_value = False

    with patch.object(
        orchestrator.engine,
        "begin",
        return_value=transaction,
    ):
        with pytest.raises(RuntimeError, match="Could not finalize"):
            orchestrator.finalize_etl_run(
                etl_run_id="test-run-id",
                status="SUCCESS",
            )


# ============================================================
# INGESTION SHORT-CIRCUIT
# ============================================================

def test_pipeline_skips_downstream_when_no_new_records(pipeline_mocks):
    set_ingestion_result(
        pipeline_mocks,
        discovered=0,
        successful=0,
        skipped=0,
        failed=0,
        source_count=0,
        loaded_count=0,
    )

    result = orchestrator.run_pipeline()

    assert result["status"] == "SUCCESS"
    assert result["outcome"] == "NO_NEW_DATA"
    assert result["etl_run_id"] == "test-etl-run-id"

    for name in [
        "run_validation",
        "run_warning_validation",
        "run_duplicate_detection",
        "run_business_exception_detection",
        "load_dimensions_incremental",
        "load_incremental_fact",
    ]:
        pipeline_mocks[name].assert_not_called()

    assert_finalized(pipeline_mocks, "SUCCESS")


def test_pipeline_skips_downstream_when_all_files_were_already_loaded(
    pipeline_mocks,
):
    set_ingestion_result(
        pipeline_mocks,
        discovered=2,
        successful=0,
        skipped=2,
        failed=0,
        source_count=0,
        loaded_count=0,
    )

    result = orchestrator.run_pipeline()

    assert result["status"] == "SUCCESS"
    assert result["outcome"] == "NO_NEW_DATA"
    assert result["ingestion"]["skipped"] == 2

    pipeline_mocks["run_validation"].assert_not_called()
    pipeline_mocks["load_incremental_fact"].assert_not_called()

    assert_finalized(pipeline_mocks, "SUCCESS")


def test_pipeline_fails_when_all_ingestion_files_fail(pipeline_mocks):
    set_ingestion_result(
        pipeline_mocks,
        discovered=2,
        successful=0,
        skipped=0,
        failed=2,
        source_count=0,
        loaded_count=0,
    )

    result = orchestrator.run_pipeline()

    assert result["status"] == "FAILED"
    assert (
        "No source rows were loaded and one or more source files failed ingestion."
        in pipeline_mocks["finalize_etl_run"].call_args.kwargs[
            "error_message"
        ]
    )

    pipeline_mocks["run_validation"].assert_not_called()
    pipeline_mocks["load_incremental_fact"].assert_not_called()

    assert_finalized(pipeline_mocks, "FAILED")


# ============================================================
# SUCCESSFUL PIPELINE
# ============================================================

def test_pipeline_completes_all_seven_steps_in_order(pipeline_mocks):
    result = orchestrator.run_pipeline()

    assert result["status"] == "SUCCESS"
    assert result["outcome"] == "COMPLETED"
    assert result["environment"] == "TEST"

    expected_order = [
        "run_ingestion",
        "run_validation",
        "run_warning_validation",
        "run_duplicate_detection",
        "run_business_exception_detection",
        "load_dimensions_incremental",
        "load_incremental_fact",
    ]

    actual_order = [
        name
        for name in expected_order
        if pipeline_mocks[name].called
    ]

    assert actual_order == expected_order

    for name in expected_order:
        pipeline_mocks[name].assert_called_once_with(
            "test-etl-run-id"
        )

    assert result["fact"]["loaded_count"] == 10
    assert_finalized(pipeline_mocks, "SUCCESS")


# ============================================================
# PARTIAL SUCCESS CLASSIFICATION
# ============================================================

@pytest.mark.parametrize(
    "step_name",
    [
        "run_validation",
        "run_warning_validation",
        "run_duplicate_detection",
        "run_business_exception_detection",
        "load_dimensions_incremental",
    ],
)
def test_pipeline_returns_partial_success_when_processing_step_is_not_success(
    pipeline_mocks,
    step_name,
):
    pipeline_mocks[step_name].return_value = {
        "status": "PARTIAL_SUCCESS",
    }

    result = orchestrator.run_pipeline()

    assert result["status"] == "PARTIAL_SUCCESS"
    assert_finalized(pipeline_mocks, "PARTIAL_SUCCESS")


def test_pipeline_returns_partial_success_when_ingestion_has_failures(
    pipeline_mocks,
):
    set_ingestion_result(
        pipeline_mocks,
        discovered=2,
        successful=1,
        skipped=0,
        failed=1,
        source_count=20,
        loaded_count=10,
    )

    result = orchestrator.run_pipeline()

    assert result["status"] == "PARTIAL_SUCCESS"
    assert result["ingestion"]["failed"] == 1

    # The pipeline continues because some records were ingested.
    pipeline_mocks["run_validation"].assert_called_once()
    pipeline_mocks["load_incremental_fact"].assert_called_once()

    assert_finalized(pipeline_mocks, "PARTIAL_SUCCESS")


def test_pipeline_returns_partial_success_when_fact_is_partial(
    pipeline_mocks,
):
    pipeline_mocks["load_incremental_fact"].return_value = {
        "status": "PARTIAL_SUCCESS",
        "candidate_count": 10,
        "loaded_count": 8,
        "rejected_count": 2,
    }

    result = orchestrator.run_pipeline()

    assert result["status"] == "PARTIAL_SUCCESS"

    kwargs = pipeline_mocks["finalize_etl_run"].call_args.kwargs
    assert kwargs["rejected_count"] == 2

    assert_finalized(pipeline_mocks, "PARTIAL_SUCCESS")


def test_pipeline_reports_all_quarantined_candidates_as_partial(
    pipeline_mocks,
):
    pipeline_mocks["load_incremental_fact"].return_value = {
        "status": "PARTIAL_SUCCESS",
        "outcome": "ALL_CANDIDATES_QUARANTINED",
        "candidate_count": 4,
        "loaded_count": 0,
        "rejected_count": 4,
    }

    result = orchestrator.run_pipeline()

    assert result["status"] == "PARTIAL_SUCCESS"
    assert result["outcome"] == "PARTIAL_RESULTS"
    assert result["fact"]["outcome"] == "ALL_CANDIDATES_QUARANTINED"
    assert pipeline_mocks["finalize_etl_run"].call_args.kwargs[
        "rejected_count"
    ] == 4
    assert_finalized(pipeline_mocks, "PARTIAL_SUCCESS")


def test_pipeline_preserves_no_fact_candidates_as_successful_no_new_data(
    pipeline_mocks,
):
    pipeline_mocks["load_incremental_fact"].return_value = {
        "status": "NO_NEW_DATA",
        "outcome": "NO_CANDIDATES",
        "candidate_count": 0,
        "loaded_count": 0,
        "rejected_count": 0,
    }

    result = orchestrator.run_pipeline()

    assert result["status"] == "SUCCESS"
    assert result["outcome"] == "NO_NEW_DATA"
    assert_finalized(pipeline_mocks, "SUCCESS")


def test_pipeline_does_not_downgrade_failed_step_to_partial(pipeline_mocks):
    pipeline_mocks["run_validation"].return_value = {"status": "FAILED"}

    result = orchestrator.run_pipeline()

    assert result["status"] == "FAILED"
    assert result["outcome"] == "STEP_FAILED"
    assert "critical_validation" in result["error_message"]
    pipeline_mocks["run_warning_validation"].assert_not_called()
    pipeline_mocks["run_duplicate_detection"].assert_not_called()
    pipeline_mocks["load_dimensions_incremental"].assert_not_called()
    pipeline_mocks["load_incremental_fact"].assert_not_called()
    assert_finalized(pipeline_mocks, "FAILED")


@pytest.mark.parametrize(
    ("step_name", "downstream_names"),
    [
        (
            "run_validation",
            [
                "run_warning_validation",
                "run_duplicate_detection",
                "run_business_exception_detection",
                "load_dimensions_incremental",
                "load_incremental_fact",
            ],
        ),
        (
            "run_warning_validation",
            [
                "run_duplicate_detection",
                "run_business_exception_detection",
                "load_dimensions_incremental",
                "load_incremental_fact",
            ],
        ),
        (
            "run_duplicate_detection",
            [
                "run_business_exception_detection",
                "load_dimensions_incremental",
                "load_incremental_fact",
            ],
        ),
        (
            "run_business_exception_detection",
            ["load_dimensions_incremental", "load_incremental_fact"],
        ),
        ("load_dimensions_incremental", ["load_incremental_fact"]),
    ],
)
def test_pipeline_stops_dependent_steps_when_a_step_reports_failed(
    pipeline_mocks,
    step_name,
    downstream_names,
):
    pipeline_mocks[step_name].return_value = {"status": "FAILED"}

    result = orchestrator.run_pipeline()

    assert result["status"] == "FAILED"
    assert "Pipeline step" in result["error_message"]
    for downstream_name in downstream_names:
        pipeline_mocks[downstream_name].assert_not_called()
    assert_finalized(pipeline_mocks, "FAILED")


def test_pipeline_stops_on_unsupported_step_status(pipeline_mocks):
    pipeline_mocks["run_duplicate_detection"].return_value = {
        "status": "UNKNOWN",
    }

    result = orchestrator.run_pipeline()

    assert result["status"] == "FAILED"
    assert "unsupported status" in result["error_message"]
    pipeline_mocks["run_business_exception_detection"].assert_not_called()
    pipeline_mocks["load_dimensions_incremental"].assert_not_called()
    pipeline_mocks["load_incremental_fact"].assert_not_called()
    assert_finalized(pipeline_mocks, "FAILED")


# ============================================================
# FAILED PIPELINE
# ============================================================

def test_pipeline_returns_failed_when_fact_loader_fails(pipeline_mocks):
    pipeline_mocks["load_incremental_fact"].return_value = {
        "status": "FAILED",
        "candidate_count": 10,
        "loaded_count": 0,
        "rejected_count": 10,
    }

    result = orchestrator.run_pipeline()

    assert result["status"] == "FAILED"

    kwargs = pipeline_mocks["finalize_etl_run"].call_args.kwargs
    assert kwargs["rejected_count"] == 10

    assert_finalized(pipeline_mocks, "FAILED")


@pytest.mark.parametrize(
    "step_name",
    [
        "run_ingestion",
        "run_validation",
        "run_warning_validation",
        "run_duplicate_detection",
        "run_business_exception_detection",
        "load_dimensions_incremental",
        "load_incremental_fact",
    ],
)
def test_pipeline_finalizes_failed_when_a_step_raises_exception(
    pipeline_mocks,
    step_name,
):
    pipeline_mocks[step_name].side_effect = RuntimeError(
        f"Simulated error in {step_name}"
    )

    result = orchestrator.run_pipeline()

    assert result["status"] == "FAILED"

    kwargs = pipeline_mocks["finalize_etl_run"].call_args.kwargs
    assert kwargs["status"] == "FAILED"
    assert f"Simulated error in {step_name}" in kwargs["error_message"]

    assert_finalized(pipeline_mocks, "FAILED")


def test_pipeline_stops_after_critical_validation_raises(
    pipeline_mocks,
):
    pipeline_mocks["run_validation"].side_effect = RuntimeError(
        "Critical validation failed"
    )

    result = orchestrator.run_pipeline()

    assert result["status"] == "FAILED"
    assert result["critical_validation"] is None

    pipeline_mocks["run_warning_validation"].assert_not_called()
    pipeline_mocks["run_duplicate_detection"].assert_not_called()
    pipeline_mocks["load_dimensions_incremental"].assert_not_called()
    pipeline_mocks["load_incremental_fact"].assert_not_called()

    kwargs = pipeline_mocks["finalize_etl_run"].call_args.kwargs
    assert "Critical validation failed" in kwargs["error_message"]

    assert_finalized(pipeline_mocks, "FAILED")


def test_cli_returns_zero_when_pipeline_succeeds():
    with patch.object(
        orchestrator,
        "run_pipeline",
        return_value={"status": "SUCCESS"},
    ) as run_pipeline:
        assert orchestrator.main() == 0

    run_pipeline.assert_called_once_with(raise_on_error=True)


def test_cli_returns_nonzero_when_a_step_reports_failed():
    with patch.object(
        orchestrator,
        "run_pipeline",
        return_value={"status": "FAILED"},
    ):
        assert orchestrator.main() == 1


def test_cli_reraises_original_step_exception_after_finalizing(
    pipeline_mocks,
):
    original_error = RuntimeError("Critical validation failed")
    pipeline_mocks["run_validation"].side_effect = original_error

    with pytest.raises(RuntimeError) as raised:
        orchestrator.run_pipeline(raise_on_error=True)

    assert raised.value is original_error
    assert_finalized(pipeline_mocks, "FAILED")


# ============================================================
# ETL COUNTERS AND FINALIZATION ERRORS
# ============================================================

def test_pipeline_passes_ingestion_counts_to_finalizer(pipeline_mocks):
    set_ingestion_result(
        pipeline_mocks,
        source_count=100,
        loaded_count=95,
    )

    pipeline_mocks["load_incremental_fact"].return_value = {
        "status": "PARTIAL_SUCCESS",
        "candidate_count": 95,
        "loaded_count": 90,
        "rejected_count": 5,
    }

    orchestrator.run_pipeline()

    kwargs = pipeline_mocks["finalize_etl_run"].call_args.kwargs

    assert kwargs["source_count"] == 100
    assert kwargs["loaded_count"] == 95
    assert kwargs["rejected_count"] == 5


def test_pipeline_does_not_finalize_when_create_etl_run_fails(
    pipeline_mocks,
):
    pipeline_mocks["create_etl_run"].side_effect = RuntimeError(
        "Cannot create ETL Run"
    )

    with pytest.raises(RuntimeError, match="Cannot create ETL Run"):
        orchestrator.run_pipeline()

    pipeline_mocks["run_ingestion"].assert_not_called()
    pipeline_mocks["finalize_etl_run"].assert_not_called()


def test_pipeline_propagates_finalization_failure(pipeline_mocks):
    pipeline_mocks["finalize_etl_run"].side_effect = RuntimeError(
        "Cannot finalize ETL Run"
    )

    with pytest.raises(RuntimeError, match="Cannot finalize ETL Run"):
        orchestrator.run_pipeline()

    pipeline_mocks["run_ingestion"].assert_called_once()


def test_finalization_failure_does_not_replace_original_step_error(
    pipeline_mocks,
):
    original_error = RuntimeError("Original duplicate detection failure")
    finalization_error = RuntimeError("Finalization connection failed")
    pipeline_mocks["run_duplicate_detection"].side_effect = original_error
    pipeline_mocks["finalize_etl_run"].side_effect = finalization_error

    result = orchestrator.run_pipeline()

    assert result["status"] == "FAILED"
    assert result["error_message"] == str(original_error)
    assert result["finalization_error"] == str(finalization_error)
    pipeline_mocks["load_dimensions_incremental"].assert_not_called()


def test_cli_reraises_original_step_error_when_finalization_also_fails(
    pipeline_mocks,
):
    original_error = RuntimeError("Original validation failure")
    pipeline_mocks["run_validation"].side_effect = original_error
    pipeline_mocks["finalize_etl_run"].side_effect = RuntimeError(
        "Finalization connection failed"
    )

    with pytest.raises(RuntimeError) as raised:
        orchestrator.run_pipeline(raise_on_error=True)

    assert raised.value is original_error

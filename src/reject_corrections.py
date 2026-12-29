"""TEST-only operator-controlled lifecycle for rejected-record corrections.

TEST_OPERATOR_ID is an audit attribution supplied by the process environment;
it is not an authenticated identity or authorization mechanism.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any, Callable

from sqlalchemy import text

from src import config
from src.database import engine
from src.fact_candidate_validation import (
    UNKNOWN_CUSTOMER_SQL,
    candidate_classification_select,
)


REJECT_TABLE = "etl_test.ETLRejectRecords"
CORRECTION_TABLE = "etl_test.ETLRejectCorrections"
RAW_TABLE = "staging_test.RawRetailTransactions"

_CORRECTED_COLUMNS = {
    "corrected_invoice_raw": ("CorrectedInvoiceRaw", 100),
    "corrected_stock_code_raw": ("CorrectedStockCodeRaw", 100),
    "corrected_description_raw": ("CorrectedDescriptionRaw", 500),
    "corrected_quantity_raw": ("CorrectedQuantityRaw", 100),
    "corrected_invoice_date_raw": ("CorrectedInvoiceDateRaw", 100),
    "corrected_price_raw": ("CorrectedPriceRaw", 100),
    "corrected_customer_id_raw": ("CorrectedCustomerIDRaw", 100),
    "corrected_country_raw": ("CorrectedCountryRaw", 100),
}
_ALLOWED_TRANSITIONS = {
    ("NEW", "INVESTIGATING"),
    ("NEW", "IGNORED"),
    ("INVESTIGATING", "READY_FOR_REPROCESS"),
    ("INVESTIGATING", "IGNORED"),
}
_UNSET = object()


def _validate_test_context() -> None:
    current_env = os.getenv("PIPELINE_ENV", "").strip().upper()
    if (
        current_env != "TEST"
        or config.PIPELINE_ENV != "TEST"
        or config.STAGING_SCHEMA != "staging_test"
        or config.ETL_SCHEMA != "etl_test"
        or config.DW_SCHEMA != "dw_test"
    ):
        raise RuntimeError(
            "Reject correction operations require PIPELINE_ENV=TEST and the "
            "staging_test, etl_test, and dw_test schemas."
        )


def _positive_id(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return value


def _operator_id() -> str:
    value = os.getenv("TEST_OPERATOR_ID")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("TEST_OPERATOR_ID must be non-empty for approval.")
    normalized = value.strip()
    if len(normalized) > 128:
        raise ValueError("TEST_OPERATOR_ID exceeds the ApprovedBy column length of 128.")
    return normalized


def _validate_notes(notes: Any) -> str:
    if not isinstance(notes, str) or not notes.strip():
        raise ValueError("CorrectionNotes must be non-empty.")
    if len(notes) > 1000:
        raise ValueError("CorrectionNotes exceeds the schema length of 1000.")
    return notes


def _validate_correction_fields(fields: Mapping[str, Any]) -> dict[str, Any]:
    unsupported = set(fields) - set(_CORRECTED_COLUMNS)
    if unsupported:
        raise ValueError(f"Unsupported correction fields: {sorted(unsupported)}.")
    normalized: dict[str, Any] = {}
    for name, value in fields.items():
        _column, max_length = _CORRECTED_COLUMNS[name]
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{name} must be a string or None.")
        if isinstance(value, str) and len(value) > max_length:
            raise ValueError(f"{name} exceeds the schema length of {max_length}.")
        normalized[name] = value
    return normalized


def _validate_nonempty_correction(fields: Mapping[str, Any]) -> None:
    if not any(value is not None for value in fields.values()):
        raise ValueError("At least one corrected raw field is required.")


def _rows(connection, statement: str, params: dict | None = None) -> list[dict]:
    result = connection.execute(text(statement), params or {})
    return [dict(row) for row in result.mappings().all()]


def _one_row(connection, statement: str, params: dict | None = None) -> dict:
    rows = _rows(connection, statement, params)
    if len(rows) != 1:
        raise LookupError("The requested TEST lifecycle record was not found uniquely.")
    return rows[0]


def _output_ids(connection, statement: str, params: dict) -> list[int]:
    return [int(row[0]) for row in connection.execute(text(statement), params).all()]


def _lock_reject_and_staging(connection, reject_record_id: int) -> dict:
    rows = _rows(
        connection,
        f"""
        SELECT R.RejectRecordID, R.RawRecordID, R.RejectStatus,
               S.RawRecordID AS StagingRawRecordID
        FROM {REJECT_TABLE} AS R WITH (UPDLOCK, HOLDLOCK)
        LEFT JOIN {RAW_TABLE} AS S WITH (HOLDLOCK)
          ON S.RawRecordID = R.RawRecordID
        WHERE R.RejectRecordID = :reject_record_id;
        """,
        {"reject_record_id": reject_record_id},
    )
    if len(rows) != 1:
        raise LookupError(f"RejectRecordID {reject_record_id} does not exist uniquely.")
    row = rows[0]
    if row["StagingRawRecordID"] != row["RawRecordID"]:
        raise ValueError("Reject and TEST staging RawRecordID do not match.")
    return row


def _lock_correction(
    connection,
    correction_id: int,
    *,
    require_raw_match: bool = True,
) -> dict:
    # This first read discovers the parent key. The reject is locked before the
    # correction is locked and re-read below, which is the shared lock order.
    initial = _one_row(
        connection,
        f"SELECT RejectRecordID FROM {CORRECTION_TABLE} WHERE CorrectionID = :correction_id",
        {"correction_id": correction_id},
    )
    reject = _lock_reject_and_staging(connection, int(initial["RejectRecordID"]))
    correction = _one_row(
        connection,
        f"""
        SELECT CorrectionID, RejectRecordID, RawRecordID, CorrectionStatus,
               CorrectionNotes, ApprovedBy, ApprovedAt, AppliedAt,
               CorrectedInvoiceRaw, CorrectedStockCodeRaw,
               CorrectedDescriptionRaw, CorrectedQuantityRaw,
               CorrectedInvoiceDateRaw, CorrectedPriceRaw,
               CorrectedCustomerIDRaw, CorrectedCountryRaw
        FROM {CORRECTION_TABLE} WITH (UPDLOCK, HOLDLOCK)
        WHERE CorrectionID = :correction_id;
        """,
        {"correction_id": correction_id},
    )
    if correction["RejectRecordID"] != reject["RejectRecordID"]:
        raise RuntimeError("Correction ownership changed while acquiring locks.")
    if require_raw_match and correction["RawRecordID"] != reject["RawRecordID"]:
        raise ValueError("Correction RawRecordID does not match its reject.")
    return {"reject": reject, "correction": correction}


def _active_corrections(connection, reject_record_id: int) -> list[dict]:
    return _rows(
        connection,
        f"""
        SELECT CorrectionID, RejectRecordID, RawRecordID, CorrectionStatus,
               ApprovedBy, ApprovedAt
        FROM {CORRECTION_TABLE} WITH (UPDLOCK, HOLDLOCK)
        WHERE RejectRecordID = :reject_record_id
          AND CorrectionStatus IN ('DRAFT', 'APPROVED')
        ORDER BY CorrectionID;
        """,
        {"reject_record_id": reject_record_id},
    )


def _candidate_select_sql() -> str:
    return candidate_classification_select("#ApprovalCandidate")


def _validate_approval_candidate(connection, correction_id: int) -> None:
    connection.execute(text("DROP TABLE IF EXISTS #ApprovalCandidate"))
    try:
        # Create the temp table in the connection's outer batch scope. A
        # parameterized SELECT INTO can be compiled as sp_executesql; a local
        # temp table created in that nested scope is dropped when it returns.
        connection.execute(text("""
            CREATE TABLE #ApprovalCandidate (
                RawRecordID bigint NOT NULL,
                InvoiceRaw nvarchar(100) COLLATE DATABASE_DEFAULT NULL,
                StockCodeRaw nvarchar(100) COLLATE DATABASE_DEFAULT NULL,
                DescriptionRaw nvarchar(500) COLLATE DATABASE_DEFAULT NULL,
                QuantityRaw nvarchar(100) COLLATE DATABASE_DEFAULT NULL,
                InvoiceDateRaw nvarchar(100) COLLATE DATABASE_DEFAULT NULL,
                PriceRaw nvarchar(100) COLLATE DATABASE_DEFAULT NULL,
                CustomerIDRaw nvarchar(100) COLLATE DATABASE_DEFAULT NULL,
                CountryRaw nvarchar(200) COLLATE DATABASE_DEFAULT NULL
            );
        """))
        connection.execute(
            text(f"""
            INSERT INTO #ApprovalCandidate (
                RawRecordID, InvoiceRaw, StockCodeRaw, DescriptionRaw,
                QuantityRaw, InvoiceDateRaw, PriceRaw, CustomerIDRaw,
                CountryRaw
            )
            SELECT
                R.RawRecordID,
                COALESCE(C.CorrectedInvoiceRaw, S.InvoiceRaw),
                COALESCE(C.CorrectedStockCodeRaw, S.StockCodeRaw),
                COALESCE(C.CorrectedDescriptionRaw, S.DescriptionRaw),
                COALESCE(C.CorrectedQuantityRaw, S.QuantityRaw),
                COALESCE(C.CorrectedInvoiceDateRaw, S.InvoiceDateRaw),
                COALESCE(C.CorrectedPriceRaw, S.PriceRaw),
                COALESCE(C.CorrectedCustomerIDRaw, S.CustomerIDRaw),
                COALESCE(C.CorrectedCountryRaw, S.CountryRaw)
            FROM {REJECT_TABLE} AS R
            INNER JOIN {RAW_TABLE} AS S WITH (HOLDLOCK)
              ON S.RawRecordID = R.RawRecordID
            INNER JOIN {CORRECTION_TABLE} AS C WITH (UPDLOCK, HOLDLOCK)
              ON C.RejectRecordID = R.RejectRecordID
             AND C.RawRecordID = R.RawRecordID
            WHERE C.CorrectionID = :correction_id;
            """), {"correction_id": correction_id})
        candidates = _rows(connection, _candidate_select_sql())
        if len(candidates) != 1:
            raise ValueError("Correction does not resolve to exactly one TEST staging candidate.")
        candidate = candidates[0]
        if not candidate["IsValid"]:
            if candidate.get("InvalidNegativePrice"):
                raise ValueError(
                    "DQ011: corrected PriceRaw must be zero or greater; "
                    "negative-price records cannot be approved for reprocessing."
                )
            raise ValueError("Corrected candidate fails the Phase 1 fact-load validation rules.")
        if candidate["AlreadyInFact"]:
            raise ValueError("Corrected candidate conflicts with an existing TEST Fact row.")
        unknown_customer_count = int(
            connection.execute(text(UNKNOWN_CUSTOMER_SQL)).scalar_one()
        )
        if unknown_customer_count != 1:
            raise ValueError(
                "TEST DimCustomer must contain exactly one UNKNOWN customer with CustomerKey = 0."
            )
    finally:
        connection.execute(text("DROP TABLE IF EXISTS #ApprovalCandidate"))


def create_correction(
    reject_record_id: int,
    raw_record_id: int,
    *,
    correction_notes: str,
    on_created: Callable[[int], None] | None = None,
    **corrected_fields: Any,
) -> int:
    """Create one DRAFT correction without changing staging or Fact."""

    _validate_test_context()
    reject_record_id = _positive_id("reject_record_id", reject_record_id)
    raw_record_id = _positive_id("raw_record_id", raw_record_id)
    notes = _validate_notes(correction_notes)
    fields = _validate_correction_fields(corrected_fields)
    _validate_nonempty_correction(fields)

    with engine.begin() as connection:
        reject = _lock_reject_and_staging(connection, reject_record_id)
        if reject["RawRecordID"] != raw_record_id:
            raise ValueError("Supplied RawRecordID does not match RejectRecordID.")
        if reject["RejectStatus"] != "INVESTIGATING":
            raise ValueError(
                "Corrections can only be created while the reject is "
                "INVESTIGATING."
            )
        active = _active_corrections(connection, reject_record_id)
        if active:
            raise ValueError("An active DRAFT or APPROVED correction already exists.")

        columns = ["RejectRecordID", "RawRecordID", "CorrectionStatus", "CorrectionNotes"]
        values = [":reject_record_id", ":raw_record_id", "'DRAFT'", ":correction_notes"]
        params: dict[str, Any] = {
            "reject_record_id": reject_record_id,
            "raw_record_id": raw_record_id,
            "correction_notes": notes,
        }
        for field_name, (column, _length) in _CORRECTED_COLUMNS.items():
            columns.append(column)
            values.append(f":{field_name}")
            params[field_name] = fields.get(field_name)
        rows = _rows(
            connection,
            f"""
            INSERT INTO {CORRECTION_TABLE}
                ({', '.join(columns)})
            OUTPUT INSERTED.CorrectionID AS CorrectionID
            VALUES ({', '.join(values)});
            """,
            params,
        )
        if len(rows) != 1:
            raise RuntimeError("Correction creation did not return exactly one CorrectionID.")
        correction_id = int(rows[0]["CorrectionID"])
        if on_created is not None:
            on_created(correction_id)
        return correction_id


def update_draft_correction(
    correction_id: int,
    *,
    correction_notes: Any = _UNSET,
    **corrected_fields: Any,
) -> int:
    """Update fields of a DRAFT correction; identity and ownership are immutable."""

    _validate_test_context()
    correction_id = _positive_id("correction_id", correction_id)
    fields = _validate_correction_fields(corrected_fields)
    if correction_notes is not _UNSET:
        correction_notes = _validate_notes(correction_notes)
    if not fields and correction_notes is _UNSET:
        raise ValueError("At least one DRAFT correction value must be supplied.")

    with engine.begin() as connection:
        locked = _lock_correction(connection, correction_id)
        correction = locked["correction"]
        if correction["CorrectionStatus"] != "DRAFT":
            raise ValueError("Only DRAFT corrections can be updated.")
        if locked["reject"]["RejectStatus"] != "INVESTIGATING":
            raise ValueError(
                "DRAFT corrections can only be updated while the reject is "
                "INVESTIGATING."
            )
        final_fields = {
            name: correction[column]
            for name, (column, _length) in _CORRECTED_COLUMNS.items()
        }
        final_fields.update(fields)
        _validate_nonempty_correction(final_fields)

        assignments = []
        params: dict[str, Any] = {"correction_id": correction_id}
        for field_name, value in fields.items():
            column = _CORRECTED_COLUMNS[field_name][0]
            assignments.append(f"{column} = :{field_name}")
            params[field_name] = value
        if correction_notes is not _UNSET:
            assignments.append("CorrectionNotes = :correction_notes")
            params["correction_notes"] = correction_notes
        rows = _output_ids(
            connection,
            f"""
            UPDATE {CORRECTION_TABLE}
            SET {', '.join(assignments)}
            OUTPUT INSERTED.CorrectionID
            WHERE CorrectionID = :correction_id AND CorrectionStatus = 'DRAFT';
            """,
            params,
        )
        if rows != [correction_id]:
            raise RuntimeError("DRAFT correction update conflicted or affected an unexpected row count.")
        return correction_id


def cancel_draft_correction(correction_id: int) -> int:
    """Cancel a DRAFT correction; approved and applied records are immutable here."""

    _validate_test_context()
    correction_id = _positive_id("correction_id", correction_id)
    with engine.begin() as connection:
        locked = _lock_correction(connection, correction_id, require_raw_match=False)
        if locked["correction"]["CorrectionStatus"] != "DRAFT":
            raise ValueError("Only DRAFT corrections can be cancelled.")
        if locked["reject"]["RejectStatus"] != "INVESTIGATING":
            raise ValueError(
                "DRAFT corrections can only be cancelled while the reject is "
                "INVESTIGATING."
            )
        rows = _output_ids(
            connection,
            f"""
            UPDATE {CORRECTION_TABLE}
            SET CorrectionStatus = 'CANCELLED'
            OUTPUT INSERTED.CorrectionID
            WHERE CorrectionID = :correction_id AND CorrectionStatus = 'DRAFT';
            """,
            {"correction_id": correction_id},
        )
        if rows != [correction_id]:
            raise RuntimeError("DRAFT correction cancellation conflicted or affected an unexpected row count.")
        return correction_id


def approve_correction(correction_id: int) -> int:
    """Validate and approve one DRAFT correction using operator audit attribution."""

    _validate_test_context()
    correction_id = _positive_id("correction_id", correction_id)
    operator_id = _operator_id()

    with engine.begin() as connection:
        locked = _lock_correction(connection, correction_id)
        reject = locked["reject"]
        correction = locked["correction"]
        if correction["CorrectionStatus"] != "DRAFT":
            raise ValueError("Only DRAFT corrections can be approved.")
        if reject["RejectStatus"] != "INVESTIGATING":
            raise ValueError(
                "Corrections can only be approved while the reject is "
                "INVESTIGATING."
            )
        active = _active_corrections(connection, int(reject["RejectRecordID"]))
        if len(active) != 1 or active[0]["CorrectionID"] != correction_id:
            raise ValueError("Approval requires exactly one active correction for the reject.")
        _validate_approval_candidate(connection, correction_id)

        rows = _output_ids(
            connection,
            f"""
            UPDATE {CORRECTION_TABLE}
            SET CorrectionStatus = 'APPROVED',
                ApprovedBy = :approved_by,
                ApprovedAt = SYSUTCDATETIME()
            OUTPUT INSERTED.CorrectionID
            WHERE CorrectionID = :correction_id
              AND RejectRecordID = :reject_record_id
              AND RawRecordID = :raw_record_id
              AND CorrectionStatus = 'DRAFT';
            """,
            {
                "approved_by": operator_id,
                "correction_id": correction_id,
                "reject_record_id": reject["RejectRecordID"],
                "raw_record_id": reject["RawRecordID"],
            },
        )
        if rows != [correction_id]:
            raise RuntimeError("Correction approval conflicted or affected an unexpected row count.")
        return correction_id


def transition_reject_status(
    reject_record_id: int,
    *,
    expected_status: str,
    target_status: str,
) -> str:
    """Apply one supported operator lifecycle transition."""

    _validate_test_context()
    reject_record_id = _positive_id("reject_record_id", reject_record_id)
    if not isinstance(expected_status, str) or not isinstance(target_status, str):
        raise ValueError("Reject statuses must be strings.")
    if (expected_status, target_status) not in _ALLOWED_TRANSITIONS:
        raise ValueError("Unsupported operator reject status transition.")

    with engine.begin() as connection:
        reject = _lock_reject_and_staging(connection, reject_record_id)
        if reject["RejectStatus"] != expected_status:
            raise RuntimeError("Reject status changed; lifecycle transition was not applied.")
        if target_status == "IGNORED" and _active_corrections(connection, reject_record_id):
            raise ValueError(
                "A reject with an active correction cannot be ignored. Cancel any DRAFT first; "
                "APPROVED corrections cannot be cancelled in this workflow."
            )
        if target_status == "READY_FOR_REPROCESS":
            approved = _rows(
                connection,
                f"""
                SELECT CorrectionID, RejectRecordID, RawRecordID, ApprovedBy, ApprovedAt
                FROM {CORRECTION_TABLE} WITH (UPDLOCK, HOLDLOCK)
                WHERE RejectRecordID = :reject_record_id
                  AND CorrectionStatus = 'APPROVED'
                ORDER BY CorrectionID;
                """,
                {"reject_record_id": reject_record_id},
            )
            if len(approved) != 1:
                raise ValueError("READY_FOR_REPROCESS requires exactly one approved correction.")
            correction = approved[0]
            if correction["RejectRecordID"] != reject_record_id:
                raise ValueError("Approved correction RejectRecordID does not match.")
            if correction["RawRecordID"] != reject["RawRecordID"]:
                raise ValueError("Approved correction RawRecordID does not match reject.")
            if not isinstance(correction["ApprovedBy"], str) or not correction["ApprovedBy"].strip():
                raise ValueError("Approved correction has no ApprovedBy.")
            if correction["ApprovedAt"] is None:
                raise ValueError("Approved correction has no ApprovedAt.")

        rows = _output_ids(
            connection,
            f"""
            UPDATE {REJECT_TABLE}
            SET RejectStatus = :target_status
            OUTPUT INSERTED.RejectRecordID
            WHERE RejectRecordID = :reject_record_id
              AND RejectStatus = :expected_status;
            """,
            {
                "reject_record_id": reject_record_id,
                "expected_status": expected_status,
                "target_status": target_status,
            },
        )
        if rows != [reject_record_id]:
            raise RuntimeError("Reject status transition conflicted or affected an unexpected row count.")
        return target_status


def get_reject_status(reject_record_id: int) -> dict:
    _validate_test_context()
    reject_record_id = _positive_id("reject_record_id", reject_record_id)
    with engine.connect() as connection:
        return _one_row(
            connection,
            f"""
            SELECT RejectRecordID, RawRecordID, RejectStatus, PrimaryRuleCode,
                   RejectedAt, ResolvedAt, ReprocessedETLRunID
            FROM {REJECT_TABLE}
            WHERE RejectRecordID = :reject_record_id;
            """,
            {"reject_record_id": reject_record_id},
        )


def get_correction_status(correction_id: int) -> dict:
    _validate_test_context()
    correction_id = _positive_id("correction_id", correction_id)
    with engine.connect() as connection:
        return _one_row(
            connection,
            f"""
            SELECT CorrectionID, RejectRecordID, RawRecordID, CorrectionStatus,
                   CASE WHEN NULLIF(LTRIM(RTRIM(ApprovedBy)), '') IS NULL THEN CAST(0 AS bit)
                        ELSE CAST(1 AS bit) END AS HasApprovalIdentity,
                   ApprovedAt, AppliedAt
            FROM {CORRECTION_TABLE}
            WHERE CorrectionID = :correction_id;
            """,
            {"correction_id": correction_id},
        )


def get_reject_lifecycle(reject_record_id: int) -> dict:
    _validate_test_context()
    reject_record_id = _positive_id("reject_record_id", reject_record_id)
    with engine.connect() as connection:
        reject = _one_row(
            connection,
            f"""
            SELECT RejectRecordID, RawRecordID, RejectStatus, PrimaryRuleCode,
                   RejectedAt, ResolvedAt, ReprocessedETLRunID
            FROM {REJECT_TABLE}
            WHERE RejectRecordID = :reject_record_id;
            """,
            {"reject_record_id": reject_record_id},
        )
        corrections = _rows(
            connection,
            f"""
            SELECT CorrectionID, RawRecordID, CorrectionStatus,
                   CASE WHEN NULLIF(LTRIM(RTRIM(ApprovedBy)), '') IS NULL THEN CAST(0 AS bit)
                        ELSE CAST(1 AS bit) END AS HasApprovalIdentity,
                   ApprovedAt, AppliedAt
            FROM {CORRECTION_TABLE}
            WHERE RejectRecordID = :reject_record_id
            ORDER BY CorrectionID;
            """,
            {"reject_record_id": reject_record_id},
        )
    return {"reject": reject, "corrections": corrections}

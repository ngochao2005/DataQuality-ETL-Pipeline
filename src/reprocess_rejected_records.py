from __future__ import annotations

import argparse
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable

from sqlalchemy import text

from src.config import DW_SCHEMA, PIPELINE_ENV
from src.database import engine
from src.fact_candidate_validation import (
    UNKNOWN_CUSTOMER_SQL,
    candidate_classification_select,
)


# This reprocessing workflow is intentionally isolated from Production.
if PIPELINE_ENV != "TEST" or DW_SCHEMA != "dw_test":
    raise RuntimeError(
        "Rejected-record reprocessing is TEST-only. "
        'Set $env:PIPELINE_ENV = "TEST" before running.'
    )

ETL_SCHEMA = "etl_test"
RAW_TABLE = "staging_test.RawRetailTransactions"
REJECT_TABLE = "etl_test.ETLRejectRecords"
CORRECTION_TABLE = "etl_test.ETLRejectCorrections"
LOG_TABLE = "etl_test.ETLExecutionLog"
FACT_TABLE = "dw_test.FactRetailTransactions"
DQ_RESULTS_TABLE = "etl_test.ETLDataQualityResults"
DUPLICATE_TABLE = "etl_test.ETLDuplicateRecords"

PIPELINE_NAME = "OnlineRetail_Reject_Reprocessing"


def _normalize_reject_ids(reject_record_ids: Iterable[int] | None) -> tuple[int, ...]:
    """Validate and stabilize the explicit reject scope before DB access."""

    if reject_record_ids is None:
        raise ValueError("reject_record_ids is required; no all-READY fallback exists.")
    if isinstance(reject_record_ids, (str, bytes)):
        raise ValueError("reject_record_ids must be an iterable of integer IDs.")

    try:
        ids = tuple(reject_record_ids)
    except TypeError as exc:
        raise ValueError("reject_record_ids must be an iterable of integer IDs.") from exc

    if not ids:
        raise ValueError("reject_record_ids must contain at least one ID.")
    if any(isinstance(value, bool) or not isinstance(value, int) for value in ids):
        raise ValueError("Every reject ID must be an integer; bool is not accepted.")
    if any(value <= 0 for value in ids):
        raise ValueError("Every reject ID must be a positive integer.")
    if len(set(ids)) != len(ids):
        raise ValueError("reject_record_ids must not contain duplicate IDs.")

    return tuple(sorted(ids))


def _normalize_etl_run_id(etl_run_id: str | None) -> str:
    if etl_run_id is None:
        return str(uuid.uuid4())
    try:
        return str(uuid.UUID(str(etl_run_id)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("etl_run_id must be a valid UUID.") from exc


def _validate_reject_rows(
    requested_ids: tuple[int, ...], rows: list[dict]
) -> None:
    rows_by_id = {row["RequestedRejectRecordID"]: row for row in rows}
    if len(rows_by_id) != len(rows) or set(rows_by_id) != set(requested_ids):
        raise ValueError("One or more requested RejectRecordIDs do not exist.")

    missing = [
        reject_id
        for reject_id in requested_ids
        if rows_by_id[reject_id]["RejectRecordID"] is None
    ]
    if missing:
        raise ValueError(f"Requested RejectRecordIDs do not exist: {missing}.")

    not_ready = [
        reject_id
        for reject_id in requested_ids
        if rows_by_id[reject_id]["RejectStatus"] != "READY_FOR_REPROCESS"
    ]
    if not_ready:
        raise ValueError(
            "Every requested reject must be READY_FOR_REPROCESS; "
            f"invalid IDs: {not_ready}."
        )

    detection_missing = [
        reject_id
        for reject_id in requested_ids
        if rows_by_id[reject_id].get("DuplicateDetectionComplete") != 1
    ]
    if detection_missing:
        raise ValueError(
            "Duplicate detection must complete for every source run before "
            f"reprocessing; unresolved IDs: {detection_missing}."
        )

    invalid_inventory = [
        reject_id
        for reject_id in requested_ids
        if rows_by_id[reject_id].get("DuplicateExcessCount") is None
        or rows_by_id[reject_id].get("DuplicateExcessCount")
        != rows_by_id[reject_id].get("DuplicateInventoryCount")
        or rows_by_id[reject_id].get("InvalidDuplicateInventoryCount") != 0
    ]
    if invalid_inventory:
        raise ValueError(
            "Duplicate detection inventory is missing or invalid for source "
            f"runs; reject IDs: {invalid_inventory}."
        )

    duplicate_excess = [
        reject_id
        for reject_id in requested_ids
        if rows_by_id[reject_id].get("IsDuplicateExcess") != 0
    ]
    if duplicate_excess:
        raise ValueError(
            "Duplicate excess RawRecordIDs cannot be reprocessed into Fact; "
            f"reject IDs: {duplicate_excess}."
        )


def _validate_correction_rows(
    requested_ids: tuple[int, ...], rows: list[dict]
) -> dict[int, dict]:
    approved_by_reject: dict[int, list[dict]] = defaultdict(list)
    reject_raw_ids: dict[int, int] = {}

    for row in rows:
        reject_id = row["RejectRecordID"]
        reject_raw_ids[reject_id] = row["RejectRawRecordID"]
        if row["CorrectionID"] is not None:
            approved_by_reject[reject_id].append(row)

    selected: dict[int, dict] = {}
    for reject_id in requested_ids:
        corrections = approved_by_reject.get(reject_id, [])
        if len(corrections) != 1:
            raise ValueError(
                f"RejectRecordID {reject_id} must have exactly one approved correction; "
                f"found {len(corrections)}."
            )
        correction = corrections[0]
        if correction["CorrectionRawRecordID"] != reject_raw_ids[reject_id]:
            raise ValueError(
                f"Approved correction {correction['CorrectionID']} RawRecordID "
                f"does not match RejectRecordID {reject_id}."
            )
        if not isinstance(correction["ApprovedBy"], str) or not correction["ApprovedBy"].strip():
            raise ValueError(
                f"Approved correction {correction['CorrectionID']} has no ApprovedBy."
            )
        if correction["ApprovedAt"] is None:
            raise ValueError(
                f"Approved correction {correction['CorrectionID']} has no ApprovedAt."
            )
        selected[reject_id] = correction

    return selected


def _validate_fact_rows(
    requested_ids: tuple[int, ...],
    expected_rows: list[dict],
    actual_rows: list[dict],
    etl_run_id: str,
) -> None:
    actual_by_id: dict[int, dict] = {}
    for row in actual_rows:
        raw_id = row["RawRecordID"]
        if raw_id in actual_by_id:
            raise RuntimeError(
                f"Fact verification requires exactly one row for RawRecordID {raw_id}."
            )
        actual_by_id[raw_id] = row

    expected_by_id = {row["RawRecordID"]: row for row in expected_rows}
    if len(expected_by_id) != len(requested_ids):
        raise RuntimeError("Expected Fact rows do not cover the requested batch.")
    if set(actual_by_id) != set(expected_by_id):
        raise RuntimeError("Inserted Fact row count does not match the requested batch.")

    for raw_id in sorted(expected_by_id):
        expected = expected_by_id[raw_id]
        actual = actual_by_id[raw_id]
        fields = (
            "ETLRunID",
            "Quantity",
            "InvoiceDate",
            "UnitPrice",
            "DateKey",
            "ProductKey",
            "CustomerKey",
            "CountryKey",
        )
        for field in fields:
            if field == "ETLRunID":
                actual_value = str(actual[field]).lower()
                expected_value = str(uuid.UUID(etl_run_id)).lower()
            else:
                actual_value = actual[field]
                expected_value = expected[field]
            if actual_value != expected_value:
                raise RuntimeError(
                    f"Fact verification failed for RawRecordID {raw_id}: "
                    f"{field} does not match the validated candidate."
                )


CREATE_REQUESTED_IDS_SQL = """
DROP TABLE IF EXISTS #ClassifiedReprocessCandidates;
DROP TABLE IF EXISTS #ReprocessCandidates;
DROP TABLE IF EXISTS #SelectedCorrections;
DROP TABLE IF EXISTS #RequestedRejects;
CREATE TABLE #RequestedRejects
(
    RejectRecordID bigint NOT NULL PRIMARY KEY
);
"""

VALIDATE_REJECTS_SQL = f"""
SELECT
    Q.RejectRecordID AS RequestedRejectRecordID,
    R.RejectRecordID,
    R.RawRecordID,
    R.RejectStatus,
    CASE WHEN DQ.DataQualityResultID IS NULL THEN 0 ELSE 1 END
        AS DuplicateDetectionComplete,
    CASE WHEN D.RawRecordID IS NULL THEN 0 ELSE 1 END AS IsDuplicateExcess,
    DQ.FailedRecords AS DuplicateExcessCount,
    (SELECT COUNT_BIG(*)
     FROM {DUPLICATE_TABLE} AS D2
     WHERE D2.ETLRunID = S.ETLRunID) AS DuplicateInventoryCount,
    (SELECT COUNT_BIG(*)
     FROM {DUPLICATE_TABLE} AS D2
     WHERE D2.ETLRunID = S.ETLRunID
       AND (
           D2.GroupRecordCount <= 1
           OR D2.RawRecordID = D2.KeptRawRecordID
           OR NOT EXISTS (
               SELECT 1 FROM {RAW_TABLE} AS R2
               WHERE R2.ETLRunID = D2.ETLRunID
                 AND R2.RawRecordID = D2.RawRecordID
           )
           OR NOT EXISTS (
               SELECT 1 FROM {RAW_TABLE} AS K2
               WHERE K2.ETLRunID = D2.ETLRunID
                 AND K2.RawRecordID = D2.KeptRawRecordID
           )
       )) AS InvalidDuplicateInventoryCount
FROM #RequestedRejects AS Q
LEFT JOIN {REJECT_TABLE} AS R WITH (UPDLOCK, HOLDLOCK)
    ON R.RejectRecordID = Q.RejectRecordID
LEFT JOIN {RAW_TABLE} AS S WITH (HOLDLOCK)
    ON S.RawRecordID = R.RawRecordID
LEFT JOIN {DQ_RESULTS_TABLE} AS DQ
    ON DQ.ETLRunID = S.ETLRunID
   AND DQ.RuleCode = 'DQ012'
LEFT JOIN {DUPLICATE_TABLE} AS D
    ON D.ETLRunID = S.ETLRunID
   AND D.RawRecordID = S.RawRecordID
ORDER BY Q.RejectRecordID;
"""

VALIDATE_CORRECTIONS_SQL = f"""
SELECT
    R.RejectRecordID,
    R.RawRecordID AS RejectRawRecordID,
    C.CorrectionID,
    C.RawRecordID AS CorrectionRawRecordID,
    C.ApprovedBy,
    C.ApprovedAt,
    C.CorrectedInvoiceRaw,
    C.CorrectedStockCodeRaw,
    C.CorrectedDescriptionRaw,
    C.CorrectedQuantityRaw,
    C.CorrectedInvoiceDateRaw,
    C.CorrectedPriceRaw,
    C.CorrectedCustomerIDRaw,
    C.CorrectedCountryRaw
FROM #RequestedRejects AS Q
INNER JOIN {REJECT_TABLE} AS R WITH (UPDLOCK, HOLDLOCK)
    ON R.RejectRecordID = Q.RejectRecordID
LEFT JOIN {CORRECTION_TABLE} AS C WITH (UPDLOCK, HOLDLOCK)
    ON C.RejectRecordID = R.RejectRecordID
   AND C.CorrectionStatus = 'APPROVED'
ORDER BY R.RejectRecordID, C.CorrectionID;
"""

CREATE_SELECTED_CORRECTIONS_SQL = """
CREATE TABLE #SelectedCorrections
(
    RejectRecordID bigint NOT NULL PRIMARY KEY,
    CorrectionID bigint NOT NULL UNIQUE
);
"""

CREATE_CANDIDATES_SQL = f"""
DROP TABLE IF EXISTS #ReprocessCandidates;
SELECT
    R.RejectRecordID,
    R.RawRecordID,
    S.ETLRunID AS SourceETLRunID,
    COALESCE(C.CorrectedInvoiceRaw, S.InvoiceRaw) AS InvoiceRaw,
    COALESCE(C.CorrectedStockCodeRaw, S.StockCodeRaw) AS StockCodeRaw,
    COALESCE(C.CorrectedDescriptionRaw, S.DescriptionRaw) AS DescriptionRaw,
    COALESCE(C.CorrectedQuantityRaw, S.QuantityRaw) AS QuantityRaw,
    COALESCE(C.CorrectedInvoiceDateRaw, S.InvoiceDateRaw) AS InvoiceDateRaw,
    COALESCE(C.CorrectedPriceRaw, S.PriceRaw) AS PriceRaw,
    COALESCE(C.CorrectedCustomerIDRaw, S.CustomerIDRaw) AS CustomerIDRaw,
    COALESCE(C.CorrectedCountryRaw, S.CountryRaw) AS CountryRaw,
    C.CorrectionID,
    C.CorrectionStatus
INTO #ReprocessCandidates
FROM #RequestedRejects AS Q
INNER JOIN {REJECT_TABLE} AS R WITH (UPDLOCK, HOLDLOCK)
    ON R.RejectRecordID = Q.RejectRecordID
INNER JOIN {RAW_TABLE} AS S
    ON S.RawRecordID = R.RawRecordID
INNER JOIN #SelectedCorrections AS SC
    ON SC.RejectRecordID = R.RejectRecordID
INNER JOIN {CORRECTION_TABLE} AS C WITH (UPDLOCK, HOLDLOCK)
    ON C.CorrectionID = SC.CorrectionID
   AND C.RejectRecordID = R.RejectRecordID
   AND C.RawRecordID = R.RawRecordID
   AND C.CorrectionStatus = 'APPROVED'
   AND NULLIF(LTRIM(RTRIM(C.ApprovedBy)), '') IS NOT NULL
   AND C.ApprovedAt IS NOT NULL
WHERE R.RejectStatus = 'READY_FOR_REPROCESS';

CREATE UNIQUE CLUSTERED INDEX IX_ReprocessCandidates_RawRecordID
    ON #ReprocessCandidates(RawRecordID);
"""

CLASSIFY_CANDIDATES_SQL = f"""
DROP TABLE IF EXISTS #ClassifiedReprocessCandidates;
SELECT CandidateClassification.*
INTO #ClassifiedReprocessCandidates
FROM (
{candidate_classification_select("#ReprocessCandidates")}
) AS CandidateClassification;

CREATE UNIQUE CLUSTERED INDEX IX_ClassifiedReprocessCandidates_RawRecordID
    ON #ClassifiedReprocessCandidates(RawRecordID);
"""

INSERT_FACT_SQL = f"""
INSERT INTO {FACT_TABLE}
(
    DateKey, ProductKey, CustomerKey, CountryKey, RawRecordID, ETLRunID,
    InvoiceNumber, InvoiceDate, Quantity, UnitPrice, TransactionType
)
SELECT
    C.DateKey,
    C.ProductKey,
    C.CustomerKey,
    C.CountryKey,
    C.RawRecordID,
    :etl_run_id,
    C.InvoiceRaw,
    C.ParsedInvoiceDate,
    C.ParsedQuantity,
    C.ParsedPrice,
    CASE
        WHEN UPPER(LTRIM(RTRIM(C.InvoiceRaw))) LIKE 'C%' THEN 'CANCELLATION'
        WHEN LTRIM(RTRIM(C.DescriptionRaw)) = 'Adjust bad debt' THEN 'BAD_DEBT_ADJUSTMENT'
        WHEN C.ParsedQuantity < 0 THEN 'NEGATIVE_QUANTITY_EXCEPTION'
        WHEN C.ParsedPrice = 0 THEN 'ZERO_PRICE'
        ELSE 'NORMAL_TRANSACTION'
    END
FROM #ClassifiedReprocessCandidates AS C
WHERE C.IsValid = 1 AND C.AlreadyInFact = 0
  AND NOT EXISTS
  (
      SELECT 1
      FROM {FACT_TABLE} AS F WITH (UPDLOCK, HOLDLOCK)
      WHERE F.RawRecordID = C.RawRecordID
  );
"""

EXPECTED_FACT_SQL = f"""
SELECT RawRecordID, ParsedInvoiceDate AS InvoiceDate, ParsedQuantity AS Quantity,
       ParsedPrice AS UnitPrice, DateKey, ProductKey, CustomerKey, CountryKey
FROM #ClassifiedReprocessCandidates
ORDER BY RawRecordID;
"""

ACTUAL_FACT_SQL = f"""
SELECT F.RawRecordID, F.ETLRunID, F.Quantity, F.InvoiceDate, F.UnitPrice,
       F.DateKey, F.ProductKey, F.CustomerKey, F.CountryKey
FROM {FACT_TABLE} AS F WITH (UPDLOCK, HOLDLOCK)
INNER JOIN #ReprocessCandidates AS C ON C.RawRecordID = F.RawRecordID
ORDER BY F.RawRecordID;
"""


def _scalar(connection, sql: str, params: dict | None = None) -> int:
    return int(connection.execute(text(sql), params or {}).scalar_one())


def reprocess_rejected_records(
    etl_run_id: str | None = None,
    reject_record_ids: Iterable[int] | None = None,
    on_run_created: Callable[[str], None] | None = None,
) -> dict:
    """Reprocess exactly the explicit TEST reject IDs in one atomic batch."""

    requested_ids = _normalize_reject_ids(reject_record_ids)
    etl_run_id = _normalize_etl_run_id(etl_run_id)
    candidate_count = 0
    loaded_count = 0

    print("=" * 72)
    print("REJECTED RECORD REPROCESSING")
    print(f"Environment : {PIPELINE_ENV}")
    print(f"DW schema   : {DW_SCHEMA}")
    print(f"Reject IDs  : {requested_ids}")
    print(f"ETL Run ID  : {etl_run_id}")
    print("=" * 72)

    # Keep a durable run record as before; all reject, correction and Fact
    # changes are performed together in the following transaction.
    with engine.begin() as connection:
        connection.execute(
            text(f"""
                INSERT INTO {LOG_TABLE} (ETLRunID, PipelineName, RunStatus)
                VALUES (:etl_run_id, :pipeline_name, 'RUNNING')
            """),
            {"etl_run_id": etl_run_id, "pipeline_name": PIPELINE_NAME},
        )
        if _scalar(
            connection,
            f"SELECT COUNT_BIG(*) FROM {LOG_TABLE} WHERE ETLRunID = :etl_run_id",
            {"etl_run_id": etl_run_id},
        ) != 1:
            raise RuntimeError("Could not verify the new reprocessing run log row.")
        if on_run_created is not None:
            on_run_created(etl_run_id)

    try:
        with engine.begin() as connection:
            connection.execute(text(CREATE_REQUESTED_IDS_SQL))
            connection.execute(
                text("INSERT INTO #RequestedRejects (RejectRecordID) VALUES (:reject_id)"),
                [{"reject_id": reject_id} for reject_id in requested_ids],
            )

            reject_rows = [
                dict(row)
                for row in connection.execute(text(VALIDATE_REJECTS_SQL)).mappings().all()
            ]
            _validate_reject_rows(requested_ids, reject_rows)

            correction_rows = [
                dict(row)
                for row in connection.execute(text(VALIDATE_CORRECTIONS_SQL)).mappings().all()
            ]
            selected_corrections = _validate_correction_rows(
                requested_ids, correction_rows
            )

            connection.execute(text(CREATE_SELECTED_CORRECTIONS_SQL))
            connection.execute(
                text("""
                    INSERT INTO #SelectedCorrections (RejectRecordID, CorrectionID)
                    VALUES (:reject_id, :correction_id)
                """),
                [
                    {"reject_id": reject_id, "correction_id": correction["CorrectionID"]}
                    for reject_id, correction in selected_corrections.items()
                ],
            )
            connection.execute(text(CREATE_CANDIDATES_SQL))
            candidate_count = _scalar(
                connection, "SELECT COUNT_BIG(*) FROM #ReprocessCandidates"
            )
            if candidate_count != len(requested_ids):
                raise RuntimeError(
                    "Validated candidate count does not match requested reject IDs."
                )

            connection.execute(text(CLASSIFY_CANDIDATES_SQL))
            summary = connection.execute(text("""
                SELECT
                    COUNT_BIG(*) AS TotalRecords,
                    SUM(CASE WHEN IsValid = 1 THEN 1 ELSE 0 END) AS ValidRecords,
                    SUM(CASE WHEN IsValid = 0 THEN 1 ELSE 0 END) AS InvalidRecords,
                    SUM(CASE WHEN AlreadyInFact = 1 THEN 1 ELSE 0 END) AS AlreadyInFact
                FROM #ClassifiedReprocessCandidates
            """)).mappings().one()

            if int(summary["TotalRecords"] or 0) != len(requested_ids):
                raise RuntimeError("Classified candidate count changed unexpectedly.")
            if int(summary["AlreadyInFact"] or 0):
                raise RuntimeError(
                    "Fact conflict: one or more requested RawRecordIDs already exist in Fact."
                )
            if int(summary["InvalidRecords"] or 0):
                negative_price_count = _scalar(
                    connection,
                    """
                    SELECT COUNT_BIG(*)
                    FROM #ClassifiedReprocessCandidates
                    WHERE InvalidNegativePrice = 1
                    """,
                )
                if negative_price_count:
                    raise ValueError(
                        "DQ011: corrected PriceRaw must be zero or greater; "
                        "negative-price records remain quarantined."
                    )
                raise RuntimeError("One or more corrected candidates failed validation.")

            unknown_count = _scalar(connection, UNKNOWN_CUSTOMER_SQL)
            if unknown_count != 1:
                raise RuntimeError(
                    "DimCustomer must contain exactly one UNKNOWN customer with CustomerKey = 0."
                )

            expected_rows = [
                dict(row)
                for row in connection.execute(text(EXPECTED_FACT_SQL)).mappings().all()
            ]
            if len(expected_rows) != len(requested_ids):
                raise RuntimeError("Expected Fact verification rows are incomplete.")

            connection.execute(
                text(INSERT_FACT_SQL), {"etl_run_id": etl_run_id}
            )
            actual_rows = [
                dict(row)
                for row in connection.execute(text(ACTUAL_FACT_SQL)).mappings().all()
            ]
            _validate_fact_rows(
                requested_ids, expected_rows, actual_rows, etl_run_id
            )
            loaded_count = len(actual_rows)

            resolved_rows = connection.execute(text(f"""
                UPDATE R
                SET RejectStatus = 'RESOLVED',
                    ResolvedAt = SYSUTCDATETIME(),
                    ReprocessedETLRunID = :etl_run_id,
                    ResolutionNotes = CASE
                        WHEN NULLIF(R.ResolutionNotes, '') IS NULL
                        THEN N'Reprocessed successfully.'
                        ELSE R.ResolutionNotes + N' Reprocessed successfully.'
                    END
                OUTPUT INSERTED.RejectRecordID
                FROM {REJECT_TABLE} AS R
                INNER JOIN #RequestedRejects AS Q
                    ON Q.RejectRecordID = R.RejectRecordID
                WHERE R.RejectStatus = 'READY_FOR_REPROCESS';
            """), {"etl_run_id": etl_run_id}).mappings().all()
            if {row["RejectRecordID"] for row in resolved_rows} != set(requested_ids):
                raise RuntimeError("Reject lifecycle update count did not match requested IDs.")

            applied_rows = connection.execute(text(f"""
                UPDATE C
                SET CorrectionStatus = 'APPLIED', AppliedAt = SYSUTCDATETIME()
                OUTPUT INSERTED.CorrectionID
                FROM {CORRECTION_TABLE} AS C
                INNER JOIN #SelectedCorrections AS SC
                    ON SC.CorrectionID = C.CorrectionID
                   AND SC.RejectRecordID = C.RejectRecordID
                WHERE C.CorrectionStatus = 'APPROVED'
                  AND C.RawRecordID = (
                      SELECT R.RawRecordID FROM {REJECT_TABLE} AS R
                      WHERE R.RejectRecordID = C.RejectRecordID
                  )
                  AND NULLIF(LTRIM(RTRIM(C.ApprovedBy)), '') IS NOT NULL
                  AND C.ApprovedAt IS NOT NULL;
            """)).mappings().all()
            expected_correction_ids = {
                correction["CorrectionID"]
                for correction in selected_corrections.values()
            }
            if {row["CorrectionID"] for row in applied_rows} != expected_correction_ids:
                raise RuntimeError("Correction lifecycle update count did not match selection.")

            completed_run_rows = connection.execute(
                text(f"""
                    UPDATE {LOG_TABLE}
                    SET EndTime = SYSUTCDATETIME(), RunStatus = 'SUCCESS',
                        SourceRecordCount = :source_count,
                        LoadedRecordCount = :loaded_count,
                        RejectedRecordCount = 0, ErrorMessage = NULL
                    OUTPUT INSERTED.ETLRunID
                    WHERE ETLRunID = :etl_run_id
                """),
                {
                    "source_count": candidate_count,
                    "loaded_count": loaded_count,
                    "etl_run_id": etl_run_id,
                },
            ).mappings().all()
            if len(completed_run_rows) != 1:
                raise RuntimeError("Reprocessing run log completion was not verified.")
    except Exception as error:
        # The business transaction has rolled back. Preserve the original
        # exception if failure-audit logging itself also fails.
        try:
            with engine.begin() as connection:
                connection.execute(
                    text(f"""
                        UPDATE {LOG_TABLE}
                        SET EndTime = SYSUTCDATETIME(), RunStatus = 'FAILED',
                            SourceRecordCount = :source_count,
                            LoadedRecordCount = 0, RejectedRecordCount = 0,
                            ErrorMessage = :error_message
                        WHERE ETLRunID = :etl_run_id
                    """),
                    {
                        "source_count": candidate_count,
                        "error_message": str(error)[:4000],
                        "etl_run_id": etl_run_id,
                    },
                )
        except Exception as audit_error:
            raise RuntimeError(
                "Reprocessing failed and the failure log could not be updated."
            ) from audit_error
        raise

    return {
        "etl_run_id": etl_run_id,
        "reject_record_ids": requested_ids,
        "candidate_count": candidate_count,
        "loaded_count": loaded_count,
        "status": "SUCCESS",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Reprocess selected TEST rejects.")
    parser.add_argument(
        "--reject-id",
        dest="reject_record_ids",
        type=int,
        action="append",
        required=True,
        help="RejectRecordID to process; may be supplied more than once.",
    )
    parser.add_argument("--etl-run-id", help="Optional UUID for this reprocessing run.")
    args = parser.parse_args()
    reprocess_rejected_records(
        etl_run_id=args.etl_run_id,
        reject_record_ids=args.reject_record_ids,
    )


if __name__ == "__main__":
    main()

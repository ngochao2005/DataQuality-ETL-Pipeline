# Báo cáo áp dụng sửa tối thiểu lỗi 547 (`RunStatus = 'NO_NEW_DATA'`)

- **Ngày thực hiện:** 2026-12-29
- **Cơ sở:** [NO_NEW_DATA_STATUS_INVESTIGATION.md](file:///d:/WorkSpace/DataQuality-ETL-Pipeline/docs/NO_NEW_DATA_STATUS_INVESTIGATION.md)
- **Phạm vi thay đổi:** Chỉ sửa `tests/integration/test_incremental_idempotency.py`. Không sửa SQL constraint, `src/`, quyền SQL, dữ liệu database hay các integration test khác.

---

## 1. File đã sửa và nội dung thay đổi

**File:** `tests/integration/test_incremental_idempotency.py`

1. Trong fixture `idempotency_results`:
   - Giữ nguyên `second_summary` trả về từ `load_incremental_fact(second_run_id)` (không chỉnh sửa `second_summary["status"]`).
   - Thêm biến `second_run_status`: ánh xạ `"NO_NEW_DATA"` → `"SUCCESS"` trước khi ghi vào `etl_test.ETLExecutionLog.RunStatus`, nhất quán với logic tại `src/orchestrator.py:343-345`.
   - Đưa `second_summary` vào dict trả về của fixture.
2. Trong test `test_second_incremental_run_is_successful_noop`:
   - Bổ sung assertion `assert second_summary["status"] == "NO_NEW_DATA"`.
   - Bổ sung assertion `assert second_summary["outcome"] == "NO_CANDIDATES"`.
   - Giữ nguyên assertion `assert run["RunStatus"] == "SUCCESS"` (xác nhận giá trị ghi vào `etl_test.ETLExecutionLog`).

---

## 2. Diff trước/sau (chỉ phần sửa của lần này)

*(Lưu ý: `tests/integration/test_incremental_idempotency.py` đã có thay đổi chưa commit từ trước trong working tree. Dưới đây là đúng phần diff được áp dụng trong lần sửa này.)*

```diff
     second_summary = load_incremental_fact(second_run_id)
+    second_run_status = (
+        "SUCCESS"
+        if second_summary["status"] == "NO_NEW_DATA"
+        else second_summary["status"]
+    )

     with engine.begin() as connection:
         connection.execute(
             text("""
                 UPDATE etl_test.ETLExecutionLog
                 SET
                     EndTime = SYSUTCDATETIME(),
                     RunStatus = :status,
                     SourceRecordCount = 0,
                     LoadedRecordCount = 0,
                     RejectedRecordCount = 0
                 WHERE ETLRunID = :run_id
             """),
             {
-                "status": second_summary["status"],
+                "status": second_run_status,
                 "run_id": second_run_id,
             },
         )
```

```diff
     return {
         "raw_ids": raw_ids,
         "fact_count": fact_count,
         "reject_count": reject_count,
         "duplicate_count": duplicate_count,
+        "second_summary": second_summary,
         "second_run": second_run,
     }
```

```diff
 def test_second_incremental_run_is_successful_noop(idempotency_results):
+    second_summary = idempotency_results["second_summary"]
     run = idempotency_results["second_run"]

+    assert second_summary["status"] == "NO_NEW_DATA"
+    assert second_summary["outcome"] == "NO_CANDIDATES"
     assert run["RunStatus"] == "SUCCESS"
     assert run["SourceRecordCount"] == 0
     assert run["LoadedRecordCount"] == 0
     assert run["RejectedRecordCount"] == 0
```

---

## 3. Kiểm tra và unit test đã chạy

| Lệnh | Kết quả |
|---|---|
| `.\.venv\Scripts\python.exe -m py_compile tests/integration/test_incremental_idempotency.py` | **Pass** (exit code `0`) |
| `.\.venv\Scripts\pytest.exe tests/unit/test_orchestrator.py tests/unit/test_incremental_fact_candidates.py -q` | **80 passed in 7.79s** (exit code `0`) |

---

## 4. Những việc chưa xác minh

- Chưa chạy integration test (`RUN_INTEGRATION_TESTS=1`) theo đúng yêu cầu.
- Chưa kết nối SQL Server `DataQualityDB` và chưa xác minh lại trực tiếp trên live DB rằng lỗi 547 đã hết khi thực thi `tests/integration/test_incremental_idempotency.py`.
- Không chỉnh sửa hay kiểm thử lại `tests/integration/test_incremental_fact_load.py`.

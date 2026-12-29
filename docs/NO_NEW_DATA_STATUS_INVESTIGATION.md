# Báo cáo điều tra lỗi 547 (`RunStatus = 'NO_NEW_DATA'`)

- **Ngày điều tra:** 2026-12-29
- **Phạm vi:** Chỉ đọc source code và SQL setup. Không chỉnh sửa code/test, không kết nối SQL Server, không chạy SQL, không chạy integration test.
- **Lỗi đang điều tra:** Integration test gặp lỗi SQL Server 547 khi fixture cập nhật `etl_test.ETLExecutionLog.RunStatus = 'NO_NEW_DATA'`, vi phạm constraint `CK_ETLTestExecutionLog_Status`.
- **Trạng thái live DB (do người dùng xác minh trực tiếp trên `DataQualityDB`):**
  - Constraint `etl_test.ETLExecutionLog.CK_ETLTestExecutionLog_Status`:
    ```sql
    ([RunStatus]='FAILED'
     OR [RunStatus]='PARTIAL_SUCCESS'
     OR [RunStatus]='SUCCESS'
     OR [RunStatus]='RUNNING')
    ```
  - Các giá trị hiện có trong bảng: `FAILED`, `PARTIAL_SUCCESS`, `RUNNING`, `SUCCESS`.

---

## Tóm tắt kết luận

| Câu hỏi | Kết luận |
|---|---|
| 1. `NO_NEW_DATA` là trạng thái của Fact loader hay toàn bộ ETL run? | Là **step-level status của Fact loader** (và là `outcome` trong Python summary của orchestrator), **không phải** `RunStatus` của `ETLExecutionLog`. |
| 2. Khi không có dữ liệu mới, orchestrator phải ghi trạng thái nào vào `ETLExecutionLog`? | **`SUCCESS`** (trong dict `summary` trả về: `status = "SUCCESS"`, `outcome = "NO_NEW_DATA"`). |
| 3. Fixture cập nhật log sai hay SQL CHECK constraint thiếu trạng thái? | **Fixture tại `tests/integration/test_incremental_idempotency.py` cập nhật log sai.** SQL CHECK constraint nhất quán trên cả live DB và toàn bộ SQL scripts. |
| 4. Phương án sửa tối thiểu? | Giữ nguyên SQL constraint, `src/orchestrator.py` và `src/load_fact_incremental.py`. Chỉ sửa fixture `idempotency_results` trong `tests/integration/test_incremental_idempotency.py` để ghi `RunStatus = 'SUCCESS'` khi `second_summary["status"] == "NO_NEW_DATA"` (tốt hơn nữa: dùng `finalize_etl_run()`). |

---

## Phân tích chi tiết và bằng chứng

### 1. `NO_NEW_DATA` là trạng thái của Fact loader hay của toàn bộ ETL run?

**Kết luận:** `NO_NEW_DATA` là trạng thái nội bộ của **bước Fact loader** (và được orchestrator tái sử dụng làm trường `outcome`, không phải `RunStatus`).

Bằng chứng:

1. **`src/load_fact_incremental.py` dòng 328–343:** hàm `_classify_fact_outcome()` trả về `("NO_NEW_DATA", "NO_CANDIDATES")` khi `candidate_count == 0`:
   ```python
   if candidate_count == 0:
       if loaded_count or rejected_count:
           raise RuntimeError(
               "Fact outcome counts do not match the candidate count."
           )
       return "NO_NEW_DATA", "NO_CANDIDATES"
   ```
2. **`src/load_fact_incremental.py` dòng 421–423 và 645–653:** `load_incremental_fact()` gán `run_status = "NO_NEW_DATA"`, `run_outcome = "NO_CANDIDATES"` vào `result_summary["status"]` và `result_summary["outcome"]`.
3. **`src/load_fact_incremental.py` dòng 639–641:** Fact loader **không sở hữu** bảng `ETLExecutionLog`:
   ```python
   # Important:
   # Do not update ETLExecutionLog here.
   # The Orchestrator owns the overall ETL Run lifecycle.
   ```
4. **`src/orchestrator.py` dòng 25–29 và 41–58:** hằng số `PROCESSING_STEP_STATUSES` chỉ gồm `{"SUCCESS", "PARTIAL_SUCCESS", "FAILED"}`. Chỉ duy nhất bước `fact` được phép trả về `NO_NEW_DATA` thông qua tham số `allow_no_new_data=True` (`src/orchestrator.py` dòng 299–303):
   ```python
   _require_supported_step_status(
       "fact",
       fact,
       allow_no_new_data=True,
   )
   ```
5. **`tests/unit/test_incremental_fact_candidates.py` dòng 397 và 491–492:** unit test xác nhận contract của Fact loader là:
   - `_classify_fact_outcome(0, 0, 0)` → `("NO_NEW_DATA", "NO_CANDIDATES")`
   - `result["status"] == "NO_NEW_DATA"` và `result["outcome"] == "NO_CANDIDATES"`

---

### 2. Khi không có dữ liệu mới, orchestrator phải ghi trạng thái nào vào `ETLExecutionLog`?

**Kết luận:** Orchestrator bắt buộc ghi **`RunStatus = 'SUCCESS'`** vào `ETLExecutionLog`. Giá trị `NO_NEW_DATA` chỉ nằm ở trường `outcome` của Python `summary`.

Bằng chứng:

1. **`src/orchestrator.py` dòng 100–117:** hàm tập trung `finalize_etl_run()` chặn mọi trạng thái ngoài tập cho phép:
   ```python
   allowed_statuses = {
       "SUCCESS",
       "PARTIAL_SUCCESS",
       "FAILED",
   }

   if status not in allowed_statuses:
       raise ValueError(f"Invalid ETL status: {status}")
   ```
   Nếu gọi `finalize_etl_run(..., status="NO_NEW_DATA")` sẽ bị từ chối bằng `ValueError` ngay ở tầng Python trước khi chạm SQL Server.
2. **`src/orchestrator.py` dòng 224–237:** nhánh không có dữ liệu mới sau ingestion (`loaded_count == 0` và `failed == 0`):
   ```python
   # No new files, or every selected file was already loaded.
   final_status = "SUCCESS"
   run_outcome = "NO_NEW_DATA"
   ```
3. **`src/orchestrator.py` dòng 343–345:** nhánh không có candidate ở bước Fact (`fact["status"] == "NO_NEW_DATA"`):
   ```python
   elif fact["status"] == "NO_NEW_DATA":
       final_status = "SUCCESS"
       run_outcome = "NO_NEW_DATA"
   ```
4. **`src/orchestrator.py` dòng 372–384:** khối `finally` gán `summary["status"] = final_status` (`"SUCCESS"`), `summary["outcome"] = run_outcome` (`"NO_NEW_DATA"`), và gọi `finalize_etl_run(..., status=final_status, ...)`.
5. **`tests/unit/test_orchestrator.py`:** cả 3 kịch bản không có dữ liệu mới đều kiểm chứng contract này:
   - `test_pipeline_skips_downstream_when_no_new_records` (dòng 250–277): `result["status"] == "SUCCESS"`, `result["outcome"] == "NO_NEW_DATA"`, `assert_finalized(pipeline_mocks, "SUCCESS")`.
   - `test_pipeline_skips_downstream_when_all_files_were_already_loaded` (dòng 280–302): tương tự.
   - `test_pipeline_preserves_no_fact_candidates_as_successful_no_new_data` (dòng 465–480): khi `load_incremental_fact` trả về `"status": "NO_NEW_DATA"`, vẫn assert `result["status"] == "SUCCESS"`, `result["outcome"] == "NO_NEW_DATA"`, và `assert_finalized(pipeline_mocks, "SUCCESS")`.

---

### 3. Fixture đang cập nhật log sai hay SQL CHECK constraint thiếu trạng thái?

**Kết luận:** **Fixture tại `tests/integration/test_incremental_idempotency.py` cập nhật log sai.** SQL CHECK constraint **không thiếu** trạng thái nào.

#### Bằng chứng từ SQL setup (khớp hoàn toàn với live DB)

| Nguồn | Dòng | Tên constraint | Tập giá trị cho phép |
|---|---|---|---|
| Live DB `DataQualityDB` (user đã xác minh) | — | `CK_ETLTestExecutionLog_Status` | `RUNNING`, `SUCCESS`, `PARTIAL_SUCCESS`, `FAILED` |
| `sql/production_setup.sql` | 53 | `CK_ETLExecutionLog_Status` | `'RUNNING','SUCCESS','PARTIAL_SUCCESS','FAILED'` |
| `sql/test_setup.sql` | 58 | `CK_ETLExecutionLogTest_Status` | `'RUNNING','SUCCESS','PARTIAL_SUCCESS','FAILED'` |
| `sql/Full_SQL.sql` | 2007 | `CK_ETLExecutionLog_Status` | `'PARTIAL_SUCCESS','FAILED','SUCCESS','RUNNING'` |
| `sql/Full_SQL.sql` | 2011 | `CK_ETLTestExecutionLog_Status` | `'FAILED','PARTIAL_SUCCESS','SUCCESS','RUNNING'` |

*(Ghi chú phụ không gây lỗi 547: `sql/test_setup.sql:58` đặt tên `CK_ETLExecutionLogTest_Status`, còn `sql/Full_SQL.sql:2011` và live DB đặt tên `CK_ETLTestExecutionLog_Status`, nhưng định nghĩa miền giá trị giống hệt nhau.)*

#### Bằng chứng từ chính file test `tests/integration/test_incremental_idempotency.py`

- **Dòng 93:** `second_summary = load_incremental_fact(second_run_id)` trả về `{"status": "NO_NEW_DATA", "outcome": "NO_CANDIDATES", ...}`.
- **Dòng 95–111:** Fixture ghi thẳng step status của Fact loader vào cột `RunStatus` của `etl_test.ETLExecutionLog`:
  ```python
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
          "status": second_summary["status"],  # <-- "NO_NEW_DATA" -> lỗi 547!
          "run_id": second_run_id,
      },
  )
  ```
- **Dòng 193–199:** Chính assertion của bài test lại mong đợi `RunStatus == "SUCCESS"`:
  ```python
  def test_second_incremental_run_is_successful_noop(idempotency_results):
      run = idempotency_results["second_run"]

      assert run["RunStatus"] == "SUCCESS"
      assert run["SourceRecordCount"] == 0
      assert run["LoadedRecordCount"] == 0
      assert run["RejectedRecordCount"] == 0
  ```
  Điều này chứng tỏ fixture tự mâu thuẫn với assertion của chính nó: dù có bỏ qua CHECK constraint đi nữa, test `test_second_incremental_run_is_successful_noop` vẫn sẽ fail vì `"NO_NEW_DATA" != "SUCCESS"`.

#### Ghi chú phụ về các integration test khác

- `tests/integration/test_incremental_fact_load.py` dòng 92–111 cũng `UPDATE etl_test.ETLExecutionLog` trực tiếp với `"status": fact_summary["status"]`. Với fixture hiện tại (có cả dòng valid và rejected), `fact_summary["status"]` là `"PARTIAL_SUCCESS"` (hợp lệ với CHECK constraint nên không gây lỗi 547), nhưng mô thức này vẫn bỏ qua `finalize_etl_run()`.

---

## 4. Phương án sửa tối thiểu, nhất quán với kiến trúc hiện tại

### Những gì **KHÔNG** nên thay đổi
- Không nới hoặc sửa `CK_ETLTestExecutionLog_Status` / `CK_ETLExecutionLog_Status` trong DB hoặc SQL scripts.
- Không sửa `src/orchestrator.py` (logic map `NO_NEW_DATA` → `SUCCESS` và guard trong `finalize_etl_run()` đã đúng).
- Không sửa `src/load_fact_incremental.py` (contract `NO_NEW_DATA` / `NO_CANDIDATES` đã được unit test khóa và orchestrator phụ thuộc vào nó).
- Không đổi quyền, không xóa dữ liệu.

### Thay đổi đề xuất (chỉ trong `tests/integration/test_incremental_idempotency.py`)

**Lựa chọn A — Tối thiểu tuyệt đối (ít dòng diff nhất):**

Trong fixture `idempotency_results` (`tests/integration/test_incremental_idempotency.py` dòng 93–111), ánh xạ `second_summary["status"]` theo đúng quy tắc của `src/orchestrator.py:343-345` trước khi ghi vào `etl_test.ETLExecutionLog`:

```python
second_run_status = (
    "SUCCESS"
    if second_summary["status"] == "NO_NEW_DATA"
    else second_summary["status"]
)
```

và truyền `"status": second_run_status` vào câu `UPDATE` ở dòng 108.

*(Có thể bổ sung kiểm tra `second_summary["status"] == "NO_NEW_DATA"` và `second_summary["outcome"] == "NO_CANDIDATES"` để giữ nguyên độ phủ cho step-level contract của Fact loader.)*

**Lựa chọn B — Nhất quán hơn về ownership (vẫn gọn, chỉ chạm 1 file test):**

Thay 2 câu raw `UPDATE etl_test.ETLExecutionLog` ở dòng 95–129 bằng cách gọi trực tiếp `finalize_etl_run()` từ `src.orchestrator` (với `second_run_status` đã map `"NO_NEW_DATA"` → `"SUCCESS"`), giúp fixture tuân theo đúng guard của orchestrator.

---

## Những gì chưa xác minh trong lần điều tra này
- Không kết nối database, không chạy SQL, không chạy integration test hoặc unit test theo đúng yêu cầu read-only.
- Định nghĩa constraint trên live DB (`CK_ETLTestExecutionLog_Status`) dựa trên thông tin người dùng đã trực tiếp xác minh và cung cấp.

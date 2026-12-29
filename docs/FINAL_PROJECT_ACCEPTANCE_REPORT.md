# Final Project Acceptance Report — `DataQuality-ETL-Pipeline`

- **Ngày nghiệm thu:** 2026-12-29
- **Kết luận tổng thể:** **`ACCEPTED (TEST Runtime Verified)`** — Hoàn thành toàn bộ mục tiêu kỹ thuật cốt lõi cho môi trường TEST với bằng chứng thực thi thực tế (411 unit tests + 16 integration tests pass trên SQL Server `DataQualityDB` dưới SQL Login `etl_test_runner` không phải `dbo`/`sysadmin`).
- **Phạm vi:** Tổng hợp nghiệm thu read-only; **không** chạy Production pipeline, **không** sửa dữ liệu Production, **không** đổi quyền SQL, **không** sửa code hay refactor.

---

## 1. Kiến trúc & Chức năng chính

| Tầng | Thành phần chính | Trạng thái |
|---|---|---|
| **Ingestion & Lineage** | `src/ingest_to_staging.py` — discover XLSX, SHA-256 hash registry (`ETLSourceFiles`), raw staging (`RawRetailTransactions`) giữ nguyên dữ liệu gốc. | Implemented & unit-tested |
| **Data Quality & Exceptions** | `DQ001–DQ004` (critical), `DQ005–DQ007` (warning), `DQ008–DQ011` (business exceptions), `DQ012` (exact duplicate detection theo 8 cột gốc, giữ `MIN(RawRecordID)`). | Implemented; `DQ012` & reject path verified live trên TEST |
| **Star Schema Warehouse** | `DimDate`, `DimCustomer` (UNKNOWN `CustomerKey = 0`), `DimCountry`, `DimProductService`, `FactRetailTransactions` (unique `RawRecordID` idempotency key). | Implemented & verified live trên TEST |
| **Incremental Load & Quarantine** | `src/load_dimensions_incremental.py`, `src/load_fact_incremental.py` — phân loại trong temp table, tách valid Fact / reject quarantine (`ETLRejectRecords`), xử lý `NO_NEW_DATA` → `ETLExecutionLog.RunStatus = 'SUCCESS'`. | Implemented & verified live trên TEST |
| **Correction & Reprocessing (TEST-only)** | `src/reject_corrections.py`, `src/reprocess_rejected_records.py` — lifecycle `DRAFT → APPROVED → APPLIED` có guard TEST-only và kiểm tra DQ012 của source run gốc. | Implemented & verified live trên TEST |
| **Orchestration** | `src/orchestrator.py` — điều phối tập trung 7 bước, ownership duy nhất cho `ETLExecutionLog`, ép `PIPELINE_ENV` (Production cần thêm `ALLOW_PRODUCTION=YES`). | Implemented & unit-tested |
| **Data Mart & Dashboard** | 6 SQL views (`mart` / `mart_test`: daily/product/country sales, ETL run monitoring, DQ monitoring, DQ summary) + read-only Streamlit app (`dashboard/app.py`, `dashboard/data.py`). | Implemented & unit-tested |
| **Security & Least-Privilege Provisioning** | `sql/security/provision_test_runner.sql` (46 object-level grants TEST, 232-name explicit `sys` view allowlist cho `public`, fail-closed `THROW 51000–51023`), `preflight_test_runner_readonly.sql`, `diagnose_public_permissions.sql`. | Provisioned & verified live trên TEST |
| **CI** | `.github/workflows/ci.yml` — `compileall` + `pytest tests/unit` trên Ubuntu/Python 3.12 (`PIPELINE_ENV=TEST`, `RUN_INTEGRATION_TESTS=0`). | Configured (remote run chưa xác minh) |

---

## 2. Phân biệt mức độ xác minh (Evidence Matrix)

### A. Đã xác minh ở Runtime thực tế (Live SQL Server)
*(Theo kết quả runtime đã được người dùng/DBA xác nhận)*
- **Unit tests:** `411 passed in 5.97s`.
- **Integration tests:** `16 passed in 2.92s` trên `DataQualityDB` (TEST schemas: `staging_test`, `etl_test`, `dw_test`, `mart_test`).
- **Danh tính thực thi:** SQL Login `etl_test_runner` (non-`dbo`, non-`sysadmin`, mapped SQL user).
- **Provisioning:** `sql/security/provision_test_runner.sql` đã chạy thành công với đúng **46 object-level grants** TEST (không có schema-wide grant, role DB/server, hay Production grant).
- **Cô lập Production (mẫu đại diện):** Đã kiểm tra **5 đối tượng Production đại diện** — không có quyền hiệu lực `SELECT`/`INSERT`/`UPDATE`/`DELETE`.
- **Fix lỗi 547 (`NO_NEW_DATA`):** `tests/integration/test_incremental_idempotency.py` đã ánh xạ step status `NO_NEW_DATA` của Fact loader → `ETLExecutionLog.RunStatus = 'SUCCESS'` và pass trong bộ 16 integration tests.

### B. Chỉ xác minh tĩnh / Unit tests (chưa chạy live)
- **Guard `THROW 51018` & allowlist 232 tên:** Đã kiểm tra tính đồng nhất 1:1 giữa `approved_sys_object` (232), `approved_sys_object_meta` (232) và `diagnose_public_permissions.sql` (`ApprovedSysObjects`: 232) bằng `tests/unit/test_database_config.py`.
- **Streamlit dashboard (`dashboard/app.py`, `dashboard/data.py`):** Đã kiểm tra query builder và tham số hóa ngày tháng qua unit tests.
- **Đường chạy Production (`PIPELINE_ENV=PRODUCTION` + `ALLOW_PRODUCTION=YES`):** Chỉ kiểm tra tĩnh và unit test guard.
- **Full `src/orchestrator.py` end-to-end với file XLSX thực trong `data/test`:** Được cover bởi unit tests với mocks.

### C. Chưa xác minh (Limitations)
- **Production live execution:** Chưa từng xác minh chạy ETL trên schema Production (đúng nguyên tắc an toàn; dự án không chạy Production pipeline tự động).
- **Dashboard live launch:** Chưa có bằng chứng xác nhận đã mở Streamlit dashboard kết nối trực tiếp vào `mart_test` dưới `etl_test_runner`.
- **Cô lập toàn bộ đối tượng Production:** Đã xác minh trên 5 đối tượng đại diện; chưa kiểm tra toàn bộ object ngoài 5 đối tượng mẫu (nếu cần audit bảo mật toàn diện).
- **GitHub Actions remote CI:** File `.github/workflows/ci.yml` đã có nhưng chưa xác nhận trạng thái run mới nhất trên GitHub.
- **Quản trị thay đổi repository:** Working tree hiện có nhiều file đã sửa và báo cáo mới chưa stage/commit (cần rà soát trước khi commit).

---

## 3. Đánh giá `README.md`

`README.md` **đã có đầy đủ** các mục bắt buộc:
- Setup / Installation (`.venv`, `requirements.txt`, `.env.example`, Windows Auth & TEST-only SQL Auth).
- Kiến trúc, sơ đồ Mermaid, star schema, DQ001–DQ012, 6 Data Mart views.
- Chạy pipeline cho cả `TEST` (`TEST_SOURCE_FILES`) và `PRODUCTION` (`ALLOW_PRODUCTION=YES`, `PRODUCTION_SOURCE_FILES`).
- Lệnh chạy Streamlit dashboard (`dashboard/app.py`).
- Lệnh chạy unit tests (`pytest tests/unit -q`) và integration tests (`RUN_INTEGRATION_TESTS=1`).

**Điểm cần cập nhật nhẹ trong `README.md` (không sửa trong task này):** Một vài đoạn mô tả trạng thái cũ vẫn ghi integration tests là *"BLOCKED"* và *"live SQL Server behavior remain unverified"*, *"dashboard has not been connected to SQL Server"*. Có thể cập nhật ngắn gọn để phản ánh đúng kết quả `411 unit passed` + `16 integration passed` trên TEST dưới `etl_test_runner`.

---

## 4. Gợi ý nội dung CV (Backend / Data Engineering Intern)

*(Chỉ dùng tính năng và số liệu đã xác minh thực tế — không bịa số liệu.)*

> **DataQuality-ETL-Pipeline — Python, SQL Server (T-SQL), SQLAlchemy, Pandas, pytest, Streamlit**
> - Designed and implemented an end-to-end ETL & data quality pipeline on Microsoft SQL Server (star schema: 4 dimensions, 1 fact table, 6 monitoring/sales views) with SHA-256 file-level idempotency and unique `RawRecordID` grain enforcement.
> - Built a 12-rule data quality framework (`DQ001–DQ012`) separating critical rejects, warnings, business exceptions, and exact-duplicate excess records, plus a TEST-only correction and selective reprocessing workflow (`DRAFT → APPROVED → APPLIED`).
> - Enforced least-privilege database security using a dedicated non-`dbo`, non-`sysadmin` SQL login (`etl_test_runner`) with **46 object-level TEST grants**, fail-closed T-SQL provisioning guards, and an explicit **232-object** `sys` view allowlist; verified zero effective DML access on 5 sampled Production tables/views.
> - Automated verification with **411 unit tests** and **16 live SQL Server integration tests** (passing in `5.97s` and `2.92s`), plus a GitHub Actions CI workflow for syntax compilation and unit tests.

---

## 5. Danh sách việc thực sự cần làm tiếp (nếu chuẩn bị demo/nộp CV)

1. *(Tùy chọn, nhỏ)* Cập nhật các dòng trạng thái cũ trong `README.md` ("BLOCKED" / "unverified") cho khớp kết quả `411 unit passed`, `16 integration passed` trên TEST.
2. *(Tùy chọn)* Khởi chạy thử Streamlit dashboard ở `PIPELINE_ENV=TEST` dưới `etl_test_runner` để chụp ảnh màn hình demo từ `mart_test`.
3. Rà soát `git status` / `git diff --stat`, loại bỏ các thư mục `.pytest-tmp-*` hoặc file tạm nếu có, và commit có chọn lọc các file nguồn/SQL/test/docs chính thức trước khi push lên GitHub.

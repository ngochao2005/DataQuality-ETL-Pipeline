# Hướng dẫn demo dự án DataQuality-ETL-Pipeline

> Thời lượng gợi ý: 7–9 phút. Hiện có thể demo kiến trúc và code tĩnh. Chỉ demo dữ liệu/dashboard live sau khi DBA xác minh target TEST, identity non-`dbo`, effective permissions và quyền đọc các view `mart_test`. Không dùng dữ liệu giả hoặc profiling CSV như kết quả ETL hiện tại.

## 1. Bài toán và mục tiêu — 45 giây

**Mở:** `README.md`, mục Business problem; `docs/data_profiling.md` nếu muốn nói về đặc điểm nguồn.

**Giải thích:** Online Retail II workbook có thể chứa thiếu hoặc sai trường, dòng trùng, hủy giao dịch và các ngoại lệ về số lượng/giá. Pipeline giữ lineage và phân loại lỗi để dữ liệu hợp lệ mới đi vào mô hình phân tích.

**Điểm phỏng vấn:** Nêu rõ đây là pipeline batch cho workbook, không phải real-time. Các CSV trong `reports/` là profiling artifacts của nguồn, không phải kết quả chạy ETL mới nhất.

## 2. Kiến trúc tổng thể — 60 giây

**Mở:** `docs/architecture.md`, sau đó `src/orchestrator.py`.

**Giải thích:** Orchestrator tạo ETL run và gọi ingestion, critical validation, warning validation, duplicate detection, business-exception detection, dimension loading và Fact loading theo thứ tự. Mỗi bước nhận cùng `ETLRunID`; orchestrator chịu trách nhiệm chốt trạng thái cuối.

**Điểm phỏng vấn:** Step 4 thêm kiểm tra trạng thái trả về ngay sau từng bước: `FAILED` hoặc status không hỗ trợ dừng downstream work. Nếu finalization cũng lỗi, lỗi xử lý ban đầu vẫn là lỗi chính.

## 3. Ingestion → Staging → Data Quality → Dimensions → Fact — 90 giây

**Mở:** `src/ingest_to_staging.py`, `src/validate_data_quality.py`, `src/validate_data_quality_warnings.py`, `src/load_dimensions_incremental.py`, `src/load_fact_incremental.py`; đối chiếu `docs/data_dictionary.md`.

**Giải thích:** File được nhận diện bằng hash và đăng ký trong ETL metadata; raw values cùng source lineage được ghi vào staging. Critical rules, warning rules và business exceptions có vai trò khác nhau. Dimension loader chèn natural keys còn thiếu. Fact loader phân loại ứng viên, quarantine dòng không hợp lệ và nạp dòng hợp lệ.

**Điểm phỏng vấn:** Fact grain là một source row được chấp nhận cho mỗi `RawRecordID`, không phải một invoice. `FactTransactionKey` là surrogate PK; `RawRecordID` duy nhất giữ lineage/idempotency. Customer thiếu có thể map UNKNOWN key 0; date, product và country mapping cần hợp lệ. Đây là mô tả source/setup scripts, chưa phải xác nhận trạng thái live database.

## 4. Duplicate detection và DQ012 — 60 giây

**Mở:** `src/detect_duplicates.py`, phần validation trong `src/load_fact_incremental.py`, `tests/unit/test_incremental_fact_candidates.py`.

**Giải thích:** DQ012 so sánh tám cột gốc. Trong mỗi group, RawRecordID nhỏ nhất là representative; các dòng còn lại được ghi vào `ETLDuplicateRecords` cùng source `ETLRunID` và ID đại diện. Với non-empty run, Fact loader cần DQ012 result và inventory hợp lệ, rồi loại duplicate excess chỉ trong cùng source run. Representative vẫn đủ điều kiện nạp.

**Điểm phỏng vấn:** Duplicate excess bị bỏ khỏi Fact candidate path, không biến thành ordinary DQ reject. Re-run không đưa excess trở lại; thiếu/mâu thuẫn DQ012 evidence fail closed. Reprocessing kiểm tra duplicate status theo original source run. Unit tests cover các nhánh này; integration runtime chưa được xác minh.

## 5. Quarantine và reprocessing — 60 giây

**Mở:** `src/fact_candidate_validation.py`, `src/reject_corrections.py`, `src/reprocess_rejected_records.py`, `docs/rejected_record_reprocessing.md`.

**Giải thích:** Fact validation đưa dòng không hợp lệ vào `ETLRejectRecords`. Correction workflow lưu correction và approval metadata; reprocessing là luồng riêng và hiện TEST-only. Duplicate excess bị từ chối ở reprocessing theo source run.

**Điểm phỏng vấn:** Giải thích lineage và trạng thái correction rõ ràng; correction không đồng nghĩa với sửa raw staging trực tiếp. Không tuyên bố cleanup hoặc reprocessing đã chạy thành công trên SQL Server.

## 6. Data Warehouse và Data Mart — 75 giây

**Mở:** `docs/data_dictionary.md`, `sql/test_setup.sql` phần Fact/dimensions và mart views, `sql/production_setup.sql` để so sánh schema intent.

**Giải thích:** Star schema gồm Fact với Date, Product, Customer và Country dimensions. Sáu mart views phục vụ ETL run monitoring, DQ monitoring/summary và daily/product/country sales.

**Điểm phỏng vấn:** `GrossSalesAmount` chỉ cộng `LineAmount` của `NORMAL_TRANSACTION`, nên không phải net sales. Fact line counts gồm nhiều TransactionType. DQ violation totals sum theo rules nên một row có thể được tính ở nhiều rule; `AveragePassRate` là trung bình không trọng số. Không có customer-level sales view được xác minh.

## 7. Dashboard và KPI — 60 giây

**Mở:** `dashboard/app.py`, `dashboard/data.py`, `docs/PROJECT_FINALIZATION_STEP_5_REPORT.md`.

**Giải thích:** Streamlit UI chỉ truy vấn các SELECT cố định trên sáu view trong `mart` hoặc `mart_test`; nó không chạy ETL và không ghi warehouse. Hiển thị run status, DQ summary/detail, daily normal sales và top product/country theo view totals. Date filter chỉ tác động daily sales.

**Điểm phỏng vấn:** KPI lấy trực tiếp từ view, không hardcode; dashboard dùng fixed query builder, schema allowlist và bind parameters. Chưa kết nối SQL Server, chưa xác minh view access hoặc live output. Có thể demo code/UI design; không trình bày số liệu live khi chưa có kết quả đã xác minh.

## 8. TEST/PRODUCTION isolation — 45 giây

**Mở:** `src/config.py`, `src/database.py`, `tests/integration/conftest.py`, `docs/PROJECT_FINALIZATION_STEP_1_REPORT.md`.

**Giải thích:** `PIPELINE_ENV` bắt buộc; TEST chọn `staging_test`, `etl_test`, `dw_test` và dashboard chọn `mart_test`. Production cần `PIPELINE_ENV=PRODUCTION` cùng `ALLOW_PRODUCTION=YES`. DB connection guard kiểm tra physical database name `DataQualityDB`; integration fixture yêu cầu TEST, từ chối Production opt-in và `USER_NAME() = 'dbo'`.

**Điểm phỏng vấn:** Database name check không pin SQL Server instance và không chứng minh database đó là môi trường cô lập. Integration readiness còn cần DBA preflight về target, SID/identity, effective permissions và không có quyền ứng dụng Production. Không mở security provisioning trong demo này.

## 9. Testing strategy và giới hạn — 45 giây

**Mở:** `docs/testing_guide.md`, `tests/unit/`, các Step 1–5 reports.

**Giải thích:** Unit tests sử dụng mocks/fakes và static source contracts để kiểm tra config, ingestion helpers, duplicate/Fact eligibility, reprocessing, orchestration và dashboard query safety. Các report gần nhất ghi nhận unit suite pass, nhưng integration tests và live SQL Server chưa chạy.

**Điểm phỏng vấn:** Phân biệt unit evidence với SQL Server syntax, constraints, permissions, concurrency và cleanup runtime. Integration tests hiện BLOCKED bởi thiếu fresh proof về dedicated TEST target, non-`dbo` identity và effective permissions. Provisioning matrix cũng thiếu `ETLSourceFiles UPDATE` cho ingestion và `ETLBusinessExceptions SELECT/INSERT` cho orchestrator path.

## Chốt demo

Kết thúc bằng ba phần có thể kiểm chứng từ repository: data lineage và idempotency quanh `RawRecordID`; DQ012 representative/excess boundary; và view-derived KPI semantics. Nói rõ chưa có bằng chứng live SQL/dashboard. Nếu được cung cấp authorized TEST runtime sau này, bước kế tiếp là hoàn thành read-only preflight và xác nhận view access trước khi bật integration tests hoặc trình bày output thật.

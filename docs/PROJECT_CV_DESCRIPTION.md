# Mô tả dự án cho CV và phỏng vấn

## Tên dự án

**DataQuality-ETL-Pipeline — Online Retail II Data Warehouse**

## Mô tả ngắn

Pipeline batch Python/T-SQL nạp workbook Online Retail II vào SQL Server staging, áp dụng data-quality và duplicate controls, nạp mô hình dimensional Fact/Dimensions, quarantine dữ liệu không hợp lệ và cung cấp các Data Mart views cho monitoring và sales analysis.

## Tech stack

Python, Pandas, OpenPyXL, SQLAlchemy, pyodbc, Microsoft SQL Server, T-SQL, pytest, Streamlit.

## Công việc và kỹ thuật đã triển khai

- Xây dựng luồng ingestion có đăng ký file theo SHA-256, giữ source lineage và hỗ trợ incremental/rerun checks.
- Tổ chức critical validation, warning rules, business exceptions và DQ012 exact-duplicate handling; giữ representative có RawRecordID thấp nhất, loại duplicate excess theo đúng ETLRunID trước Fact loading.
- Thiết kế/nạp star schema với Date, Product, Customer, Country dimensions; duy trì Fact grain theo `RawRecordID`, xử lý UNKNOWN customer member và quarantine các Fact candidate không hợp lệ.
- Triển khai correction/approval và TEST-only rejected-record reprocessing; orchestration có run status, fail-fast handling và kiểm thử unit bằng mocks/fakes.
- Tạo read-only Streamlit client cho sáu SQL Data Mart views, trình bày ETL/DQ monitoring và daily/product/country summaries bằng KPI lấy từ query results.

## Phiên bản ngắn cho CV

Built a Python and SQL Server batch ETL pipeline for Online Retail II with file-level lineage, DQ validation, run-scoped duplicate handling, incremental dimensional loading, reject/reprocessing workflows, and a read-only Streamlit dashboard over SQL Data Mart views. Added unit coverage for orchestration, Fact eligibility, environment routing, and dashboard query safety.

## Phiên bản giới thiệu trong phỏng vấn

“Tôi xây dựng một pipeline batch cho dữ liệu Online Retail II từ workbook vào SQL Server. Pipeline đăng ký file và ETL run, giữ lineage đến từng `RawRecordID`, chạy validation và business-exception checks, rồi nạp dimensions và Fact theo incremental path. Với DQ012, hệ thống chọn RawRecordID nhỏ nhất làm duplicate representative và loại excess rows theo source ETLRunID trước khi nạp Fact; các Fact candidate không hợp lệ được quarantine, còn correction/reprocessing hiện là luồng TEST-only riêng. Warehouse dùng star schema với bốn dimensions và sáu mart views cho ETL, DQ, daily sales, product và country monitoring. Tôi có unit tests cho phần orchestration và query contracts, nhưng chưa xác minh live SQL Server hoặc chạy integration suite; dashboard cũng chưa được kết nối với database. Vì vậy tôi trình bày code, mô hình và test evidence tĩnh, không nhận pipeline đã deploy Production hay có kết quả live.”

## Phạm vi tuyên bố

- Unit test pass counts chỉ nên nêu kèm report và thời điểm chạy; không suy ra database runtime readiness.
- Integration tests chưa được chạy trong các bước Finalization 1–5.
- Dashboard source đã được tạo và unit-tested; live SQL Server connection, Data Mart permissions và returned metrics chưa xác minh.
- Production code path có guard/opt-in nhưng chưa có bằng chứng triển khai hoặc chạy Production.
- Không gọi pipeline real-time; không nêu performance benchmark.
- `reports/*.csv` là profiling artifacts của nguồn, không phải kết quả ETL hiện tại.

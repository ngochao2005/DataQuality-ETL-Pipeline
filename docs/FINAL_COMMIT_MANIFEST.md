# Final Commit Manifest — `DataQuality-ETL-Pipeline`

- **Ngày tạo:** 2026-12-29
- **Phạm vi:** Read-only. Không thực thi `git add`, `commit`, `reset`, `clean`, `checkout`, `push`; không sửa source, SQL, tests, `README.md`, `.gitignore` hay `requirements.txt`; không xóa `.pytest-tmp-*`.

---

## 1. Kết quả kiểm tra `requirements.txt`

- **Encoding / BOM / Line endings:** **UTF-16 LE with BOM** (`0xFF 0xFE`), CRLF (`\r\n`) — **giống hệt `HEAD`** (`580` bytes → `618` bytes, `+38` bytes).
- **Nội dung thay đổi duy nhất:** **thêm có chủ đích** một dependency cho Streamlit dashboard:
  ```text
  + streamlit==1.67.0
  ```
- **Kết luận:** **Không phải lỗi encoding mới.** `git diff --stat` hiển thị `Bin` vì `HEAD` vốn đã là UTF-16 LE. An toàn để commit nguyên trạng. *(Lưu ý nhỏ: nếu muốn `git diff` dạng text đẹp hơn trong tương lai, có thể cân nhắc chuyển sang UTF-8 không BOM ở một commit riêng.)*

---

## 2. Phân loại báo cáo Markdown mới trong `docs/`

### `KEEP` (11 file — tài liệu chính thức, acceptance, security & bằng chứng quan trọng)
- `docs/FINAL_PROJECT_ACCEPTANCE_REPORT.md`
- `docs/README_ACCEPTANCE_ALIGNMENT_REPORT.md`
- `docs/PRE_COMMIT_GIT_REVIEW.md`
- `docs/FINAL_COMMIT_MANIFEST.md`
- `docs/PROJECT_CV_DESCRIPTION.md`
- `docs/PROJECT_DEMO_GUIDE.md`
- `docs/NO_NEW_DATA_STATUS_INVESTIGATION.md`
- `docs/NO_NEW_DATA_STATUS_FIX_REPORT.md`
- `docs/SECURITY_PUBLIC_PERMISSION_ALLOWLIST_FIX_REPORT.md`
- `docs/SECURITY_DIAGNOSTIC_ALLOWLIST_SYNC_REPORT.md`
- `docs/SECURITY_PROVISIONING_FINAL_READINESS.md`

### `OPTIONAL` (~52 file — báo cáo từng phase/audit có giá trị lịch sử)
- Các báo cáo `PHASE_1_*` … `PHASE_3_7_*`, `PROJECT_FINALIZATION_STEP_1..6_*`, `SECURITY_B4_*`, `SECURITY_PROVISIONING_V2_*`, `SECURITY_PROVISIONING_FINAL_PREFLIGHT.md`, `SECURITY_PROVISIONING_FINAL_GUARD_FIX_REPORT.md`, `SECURITY_PUBLIC_PERMISSION_INVENTORY_REPORT.md`, `TEST_*`, `FINAL_ETL_PIPELINE_HARDENING_REPORT.md`, `FINAL_PROJECT_GAP_ASSESSMENT.md`, `FINAL_PUBLIC_PERMISSION_AND_PROVISIONING_SECURITY_REPORT.md`, `FINAL_TEST_*`, `FULL_PROJECT_PORTFOLIO_AUDIT.md`, `INCREMENTAL_CANDIDATES_FIX_REPORT.md`, `INTEGRATION_TEST_*`, `PRODUCTION_ENVIRONMENT_READINESS_REPORT.md`, `ETL_OPERATIONAL_READINESS_REPORT.md`, `PROJECT_HANDOVER_REPORT.md`, `integration_*`, `isolation_*`, `p1_3_1_*`, `preflight_*`, `rejected_record_reprocessing.md`, `sql_server_*`, `test_production_isolation_audit.md`.
- An toàn để commit nếu muốn giữ toàn bộ audit trail, hoặc để local nếu muốn lịch sử Git gọn.

### `EXCLUDE` (không commit)
- `docs/security_public_permissions_diagnostic.csv` (raw SSMS export, đã bị `*.csv` ignore).
- `project_structure.txt` (snapshot sinh tự động, không cần trong Git).

---

## 3. Phân loại an toàn các SQL script mới

| Script | Phân loại | Ghi chú |
|---|---|---|
| `sql/security/preflight_test_runner_readonly.sql` | **Read-only diagnostic/preflight** | Chỉ chứa `SELECT`, an toàn để commit. |
| `sql/security/diagnose_public_permissions.sql` | **Read-only diagnostic/preflight** | Chỉ 1 câu `SELECT`, đồng nhất 232-name allowlist. |
| `sql/audit_preflight_readonly_metadata.sql` | **Read-only diagnostic/preflight** | Audit metadata read-only. |
| `sql/verify_preflight_readonly_permissions.sql` | **Read-only diagnostic/preflight** | Kiểm tra effective permissions read-only. |
| `sql/security/provision_test_runner.sql` | **TEST-only, có khả năng thay đổi quyền TEST** | Chỉ cấp 46 object-level grants trên TEST schemas cho `etl_test_runner`, khóa `DESKTOP-IMDB0IM\SQLEXPRESS` / `DataQualityDB`, fail-closed `THROW 51000–51023`, không chứa password hay `CREATE LOGIN`. An toàn để commit làm artifact quản trị. |
| `sql/migrations/test_add_fact_transaction_type_check.sql` | **TEST-only migration** | Chỉ tác động schema TEST (`dw_test`), idempotent. |
| `sql/create_preflight_readonly_user.sql` | **TEST-only / cần review DBA trước khi chạy** | Tạo plan/script chuẩn bị user read-only; không tự chạy. |

---

## 4. Kiểm tra nội dung nhạy cảm

- **`.env.example`:** Sạch — chỉ chứa placeholder (`DB_SERVER=localhost`, `DB_AUTH_MODE=windows`, `PIPELINE_ENV=TEST`, `ALLOW_PRODUCTION=NO`), không có mật khẩu hay token.
- **SQL scripts mới:** Không chứa password, connection string hay private key.
- **`.env`, `sql/Full_SQL.sql`, `*.bak`, `*.log`, `*.xlsx`:** Không được track, không staged.

---

## 5. Đề xuất nhóm Commit & lệnh `git add` (CHỈ THAM KHẢO — CHƯA THỰC THI)

### Nhóm 1: Core ETL, config & dependencies (17 file)
```powershell
git add .env.example requirements.txt scripts/create_test_source.py src/config.py src/database.py src/detect_business_exceptions.py src/detect_duplicates.py src/fact_candidate_validation.py src/ingest_test_data.py src/ingest_to_staging.py src/load_dimensions_incremental.py src/load_fact_incremental.py src/orchestrator.py src/reject_corrections.py src/reprocess_rejected_records.py src/validate_data_quality.py src/validate_data_quality_warnings.py
```

### Nhóm 2: SQL TEST setup, migrations & security scripts (8 file)
```powershell
git add sql/test_setup.sql sql/migrations/test_add_fact_transaction_type_check.sql sql/security/provision_test_runner.sql sql/security/preflight_test_runner_readonly.sql sql/security/diagnose_public_permissions.sql sql/audit_preflight_readonly_metadata.sql sql/create_preflight_readonly_user.sql sql/verify_preflight_readonly_permissions.sql
```

### Nhóm 3: Read-only Streamlit dashboard (3 file)
```powershell
git add dashboard/__init__.py dashboard/app.py dashboard/data.py
```

### Nhóm 4: Unit & integration tests (20 file)
```powershell
git add tests/conftest.py tests/integration/conftest.py tests/integration/test_database_connection.py tests/integration/test_incremental_fact_load.py tests/integration/test_incremental_idempotency.py tests/integration/test_reprocessing_outcomes.py tests/unit/conftest.py tests/unit/test_config.py tests/unit/test_dashboard_data.py tests/unit/test_database_config.py tests/unit/test_etl_run_guards.py tests/unit/test_incremental_fact_candidates.py tests/unit/test_ingestion_helpers.py tests/unit/test_legacy_ingestion.py tests/unit/test_load_dimensions_incremental.py tests/unit/test_orchestrator.py tests/unit/test_reject_corrections.py tests/unit/test_reprocess_rejected_records.py tests/unit/test_sql_isolation.py tests/unit/test_test_source_generator.py
```

### Nhóm 5: Tài liệu chính thức & báo cáo `KEEP` (18 file)
```powershell
git add README.md docs/architecture.md docs/data_dictionary.md docs/data_profiling.md docs/data_quality_rule_catalog.md docs/etl_pipeline.md docs/testing_guide.md docs/FINAL_PROJECT_ACCEPTANCE_REPORT.md docs/README_ACCEPTANCE_ALIGNMENT_REPORT.md docs/PRE_COMMIT_GIT_REVIEW.md docs/FINAL_COMMIT_MANIFEST.md docs/PROJECT_CV_DESCRIPTION.md docs/PROJECT_DEMO_GUIDE.md docs/NO_NEW_DATA_STATUS_INVESTIGATION.md docs/NO_NEW_DATA_STATUS_FIX_REPORT.md docs/SECURITY_PUBLIC_PERMISSION_ALLOWLIST_FIX_REPORT.md docs/SECURITY_DIAGNOSTIC_ALLOWLIST_SYNC_REPORT.md docs/SECURITY_PROVISIONING_FINAL_READINESS.md
```

---

## 6. File giữ local only (KHÔNG commit)

- `.env`
- `.venv/`, `__pycache__/`, `.pytest_cache/`
- 15 thư mục `.pytest-tmp-*` (`Permission denied`)
- `sql/Full_SQL.sql`
- `src/ingest_to_staging.py.bak`
- `data/raw/`, `data/test/`, `data/test_ingestion/` (`*.xlsx`)
- `docs/security_public_permissions_diagnostic.csv`
- `project_structure.txt` (khuyến nghị loại khỏi commit)

---

## 7. Vấn đề chưa giải quyết

- Quyết định có muốn commit ~52 báo cáo `OPTIONAL` trong `docs/` hay giữ gọn chỉ commit 11 báo cáo `KEEP`.
- 15 thư mục `.pytest-tmp-*` vẫn bị khóa quyền ACL cục bộ (không ảnh hưởng Git nếu không `git add .`).
- Có thể cân nhắc chuẩn hóa `requirements.txt` từ UTF-16 LE sang UTF-8 không BOM ở commit bảo trì sau.

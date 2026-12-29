# Báo cáo đồng bộ Allowlist `public` system view từ kết quả chẩn đoán CSV

- **Ngày thực hiện:** 2026-12-29
- **Nguồn dữ liệu:** `docs/security_public_permissions_diagnostic.csv` (234 dòng, 14 cột, không có header)
- **Phạm vi:** Chỉ cập nhật explicit allowlist trong `sql/security/provision_test_runner.sql` và `tests/unit/test_database_config.py`. Không kết nối SQL Server, không chạy provisioning, không thay đổi quyền DB.

---

## 1. Thống kê từ `docs/security_public_permissions_diagnostic.csv`

| Phân loại | Số dòng | Ghi chú |
|---|---:|---|
| `APPROVED` | **57** | 2 quyền database-level metadata + 55 `sys` view đã có sẵn |
| `VALID_SYSTEM_VIEW_NOT_ALLOWLISTED` | **177** | Toàn bộ 177/177 đều thỏa: `schema_name = sys`, `is_ms_shipped = 1`, `is_view = 1`, `class = 1`, `minor_id = 0`, `permission_name = SELECT`, `state = G` |
| `UNRESOLVED_OR_INVALID` | **0** | Không có dòng nào không xác minh được hoặc sai điều kiện |
| **Tổng** | **234** | |

---

## 2. File đã cập nhật

1. **`sql/security/provision_test_runner.sql`**
   - Giữ nguyên **55 tên** cũ.
   - Bổ sung **177 tên** đã xác minh từ CSV vào **cả hai** nhánh allowlist (`approved_sys_object` và `approved_sys_object_meta`).
   - Tổng số tên explicit allowlist sau cập nhật: **232 tên** (không trùng lặp, hai nhánh giống hệt nhau: `IDENTICAL_BOTH_BRANCHES: True`).
   - Không dùng wildcard, không dùng blanket `major_id < 0`.
   - Giữ nguyên **46 quyền TEST** cho `etl_test_runner`, không thêm quyền Production.
2. **`tests/unit/test_database_config.py`**
   - Cập nhật `expected` trong `test_public_sys_object_allowlist_is_explicit_and_matches_verified_names` lên đúng **232 tên** và `assert len(actual) == 232`.

---

## 3. Kết quả kiểm thử

| Lệnh | Kết quả |
|---|---|
| `.\.venv\Scripts\pytest.exe tests/unit/test_database_config.py -v` | **`120 passed in 1.51s`** |
| `.\.venv\Scripts\pytest.exe tests/unit -v` | **`410 passed in 8.82s`** |

---

## 4. Rủi ro chưa xác minh

- Chưa chạy lại `sql/security/provision_test_runner.sql` trên SQL Server `DataQualityDB` để xác nhận guard `THROW 51018` pass thực tế.
- Sau khi DBA thực thi provisioning thành công, cần chạy lại Sections `D1–D3` của `sql/security/preflight_test_runner_readonly.sql` bằng login `etl_test_runner` để kiểm chứng effective permissions.

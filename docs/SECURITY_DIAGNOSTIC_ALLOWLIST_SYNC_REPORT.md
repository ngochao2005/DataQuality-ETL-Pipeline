# Báo cáo đồng bộ Allowlist giữa Diagnostic và Provisioning Script

- **Ngày thực hiện:** 2026-12-29
- **Phạm vi:** Chỉ đồng bộ allowlist trong `sql/security/diagnose_public_permissions.sql` và bổ sung unit test trong `tests/unit/test_database_config.py`. Không sửa `provision_test_runner.sql`, không sửa 46 quyền TEST, không kết nối SQL Server, không chạy provisioning.

---

## 1. Nguyên nhân sai lệch

Khi đồng bộ 177 tên mới từ CSV vào `sql/security/provision_test_runner.sql` (55 → 232 tên) và `tests/unit/test_database_config.py`, file chẩn đoán `sql/security/diagnose_public_permissions.sql` vẫn giữ danh sách cũ **55 tên** và chuỗi thông báo `"55-name allowlist"`. Do đó khi chạy lại diagnostic trong SSMS, 177 dòng vẫn bị phân loại là `VALID_SYSTEM_VIEW_NOT_ALLOWLISTED`.

---

## 2. File đã thay đổi

1. **`sql/security/diagnose_public_permissions.sql`**
   - Đồng bộ `ApprovedSysObjects` từ **55 tên** lên đúng **232 tên** trích xuất trực tiếp từ `sql/security/provision_test_runner.sql`.
   - Đổi toàn bộ thông báo từ `55-name` sang `232-name`.
   - Giữ nguyên toàn bộ điều kiện xác minh (`class = 1`, `minor_id = 0`, `schema_name = sys`, `permission_name = SELECT`, `state = G`, `IsMSShipped = 1`, `IsView = 1`).
2. **`tests/unit/test_database_config.py`**
   - Bổ sung test `test_diagnostic_public_permission_allowlist_matches_provisioning` kiểm tra `ApprovedSysObjects` khớp chính xác với `_public_sys_object_allowlist()` (232 tên), có `"232-name"` và không còn `"55-name"`.

---

## 3. Số lượng tên trong từng allowlist

| Vị trí | Số tên | Trạng thái |
|---|---:|---|
| `sql/security/provision_test_runner.sql` — `approved_sys_object` | **232** | Đồng nhất |
| `sql/security/provision_test_runner.sql` — `approved_sys_object_meta` | **232** | Đồng nhất |
| `sql/security/diagnose_public_permissions.sql` — `ApprovedSysObjects` | **232** | Đồng nhất |

Xác minh tự động: `ALL_THREE_IDENTICAL: True`.

---

## 4. Kết quả kiểm thử

| Lệnh | Kết quả |
|---|---|
| `.\.venv\Scripts\pytest.exe tests/unit/test_database_config.py -q --tb=short` | **`121 passed in 1.30s`** |
| `.\.venv\Scripts\pytest.exe tests/unit -q` | **`411 passed in 7.74s`** |

---

## 5. Phần chưa xác minh

- Chưa chạy lại `sql/security/diagnose_public_permissions.sql` trên live SQL Server `DataQualityDB` để xác nhận **0** dòng `VALID_SYSTEM_VIEW_NOT_ALLOWLISTED` và **0** dòng `UNRESOLVED_OR_INVALID`.
- **Chưa tuyên bố provisioning sẵn sàng** cho đến khi diagnostic thực tế được chạy lại và xác nhận.

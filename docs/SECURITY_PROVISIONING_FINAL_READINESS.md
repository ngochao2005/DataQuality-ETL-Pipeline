# Final Read-Only Readiness Review: Security Provisioning (`etl_test_runner`)

- **Ngày review:** 2026-12-29
- **Phạm vi:** Read-only final review. Không sửa code/SQL/test, không kết nối SQL Server, không thực thi SQL hay provisioning.
- **File trọng tâm:**
  - `sql/security/provision_test_runner.sql`
  - `sql/security/preflight_test_runner_readonly.sql`
  - `tests/unit/test_database_config.py`
  - `docs/SECURITY_PROVISIONING_FINAL_GUARD_FIX_REPORT.md`

---

## Verdict

**`READY` (về mặt tĩnh — sẵn sàng để DBA chạy provisioning trong một session duy nhất trên `DESKTOP-IMDB0IM\SQLEXPRESS` / `DataQualityDB`).**

---

## 1. Kết quả kiểm tra 8 hạng mục

| # | Hạng mục | Kết quả | Bằng chứng |
|---:|---|---|---|
| 1 | **Cú pháp T-SQL & tương thích SQL Server Express** | **PASS (tĩnh)** | Sử dụng cú pháp T-SQL chuẩn SQL Server 2012+ (tương thích SQL Server Express): `THROW`, `TRY/CATCH`, `SET XACT_ABORT ON`, `VALUES`, `COLLATE DATABASE_DEFAULT`, `OBJECT_ID`, `OBJECT_SCHEMA_NAME`, `OBJECT_NAME`, `OBJECTPROPERTYEX`, `SERVERPROPERTY`, phân tách batch bằng `GO`. |
| 2 | **Guard `THROW 51018` (2 nhánh)** | **PASS** | Cả hai nhánh đều yêu cầu `class = 1`, `minor_id = 0`, `permission_name = N'SELECT'`, `state = 'G'`, không dùng blanket `major_id < 0`. Nhánh 1 resolve qua `sys.all_objects` + `sys.schemas` (`name = N'sys'`). Nhánh 2 fallback qua `OBJECT_SCHEMA_NAME = N'sys'`, `OBJECT_NAME IS NOT NULL`, `OBJECTPROPERTYEX(..., 'IsMSShipped') = 1`, `OBJECTPROPERTYEX(..., 'IsView') = 1`. |
| 3 | **Allowlist 55 tên ở 2 nhánh giống hệt nhau** | **PASS** | `approved_sys_object` (nhánh 1) và `approved_sys_object_meta` (nhánh 2) đều có đúng **55 tên** trùng khớp 1:1 (đã bổ sung `all_objects`), không trùng lặp. |
| 4 | **Đủ 24 system view + `all_objects` đã được DBA xác minh** | **PASS** | 15 / 15 view từ `master.sys.all_objects`, 9 / 9 view còn lại (`pdw_*`, `materialized_views`) và `sys.all_objects` (`major_id = -101`, `IsMSShipped = 1`, `IsView = 1`) đều nằm trong cả 2 nhánh allowlist 55 tên. |
| 5 | **Permission matrix đúng 46 quyền TEST** | **PASS** | `@AllowedObjectPermissions` và khối `GRANT` khớp 1:1 đúng **46 quyền TEST** (`staging_test`: 4, `etl_test`: 25, `dw_test`: 11, `mart_test`: 6 view `SELECT`-only). Unit tests đã pass: `test_database_config.py` (`120 passed in 1.81s`), toàn bộ `tests/unit` (`410 passed in 9.46s`). |
| 6 | **Transaction, rollback, session marker & khả năng chạy lại** | **PASS** | `SET XACT_ABORT ON`, `BEGIN TRY ... BEGIN TRANSACTION ... COMMIT`, `BEGIN CATCH IF XACT_STATE() <> 0 ROLLBACK TRANSACTION; THROW; END CATCH`. Marker `#etl_test_runner_server_preflight` khóa `@@SPID` + GUID giữa `master` và `DataQualityDB` (`THROW 51009`). Rerun an toàn nhờ `IF @UserId IS NULL CREATE USER` và audit allowlist 46 quyền. |
| 7 | **Không có quyền Production, schema-wide, role hay server permission ngoài phạm vi** | **PASS** | Không có `GRANT` lên `[staging]`, `[etl]`, `[dw]`, `[mart]`; không có `ON SCHEMA::`, `DENY`, `REVOKE`, `ALTER ROLE`, `CREATE LOGIN`, `PASSWORD =`, `EXECUTE`, `ALTER`, `CONTROL` hay fixed role (`db_owner`, `db_datareader`, `db_datawriter`, `db_ddladmin`). |
| 8 | **Đánh giá an toàn thực thi trên instance hiện tại** | **READY (có lưu ý)** | Các kiểm soát fail-closed đầy đủ, server guard khóa `DESKTOP-IMDB0IM\SQLEXPRESS`, DB guard khóa `DataQualityDB`. Chỉ thực thi bởi DBA trong một session duy nhất. |

---

## 2. Rủi ro còn lại và hướng xử lý

1. **Chưa parse/thực thi trực tiếp trên SQL Server:** Mọi xác minh hiện tại là tĩnh + unit tests Python. Sau khi DBA chạy provisioning thành công, cần chạy lại Sections `D1–D3` của `sql/security/preflight_test_runner_readonly.sql` bằng chính login `etl_test_runner` để xác nhận effective permissions thực tế.
2. **Quyền `DELETE` cấp bảng trên các bảng TEST dùng cleanup:** Đúng với fixture `cleanup_owned_test_rows`; chỉ chạy trên `DataQualityDB` TEST đã xác nhận.

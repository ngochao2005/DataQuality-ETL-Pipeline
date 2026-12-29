# Preflight Read-Only Account Setup

Status: PREPARED / NOT EXECUTED. Runtime permissions are **NOT VERIFIED**.

No login, database user, grant, revocation, or database object was created by this repository work. `sql/create_preflight_readonly_user.sql` is a **read-only plan generator**: it checks catalog state and prints proposed statements, but executes neither `CREATE USER` nor `GRANT`. It cannot declare provisioning complete.

## Scope and 20-object review

The approved list is object-level `SELECT` on these TEST tables and views only. It is repeated in both SQL files; static tests require the two lists to match and each listed object to exist in `sql/test_setup.sql`.

| Schema / object | Type | Consumer or query need | Why SELECT is needed | Can exclude? |
|---|---|---|---|---|
| `staging_test.RawRetailTransactions` | Table | Data-quality, duplicate, exception, fact-load and reprocessing queries | Inspect source rows and lineage during TEST preflight | Only if row-level staging inspection is out of scope |
| `staging_test.vw_TestRawRetailTransactions` | View | Manual filtered raw-data review; view is defined in `test_setup.sql` | Inspect the TEST/loaded-file-filtered staging projection | Yes, if preflight does not use the filtered projection; no runtime-code consumer was found |
| `etl_test.ETLExecutionLog` | Table | Orchestrator run metadata and monitoring | Check run identity/status and operational metadata | Only if run-level checks are removed from preflight |
| `etl_test.ETLSourceFiles` | Table | Ingestion lifecycle and raw-row lineage joins | Check file registration, hash/status and TEST marker | Only if source-file provenance is out of scope |
| `etl_test.ETLDataQualityResults` | Table | Critical/warning validation and DQ monitoring queries | Inspect rule-level pass/fail summaries | Only if DQ result inspection is out of scope |
| `etl_test.ETLRejectRecords` | Table | Fact-loader and rejected-record reprocessing queries | Inspect invalid-row reasons and reprocessing state | Only if reject review is out of scope |
| `etl_test.ETLRejectCorrections` | Table | `reprocess_rejected_records.py` correction lookup | Inspect approved TEST correction state | Yes, if correction reprocessing is excluded from this preflight |
| `etl_test.ETLDuplicateRecords` | Table | Duplicate-detection output | Inspect duplicate classification | Yes, if duplicate output is excluded |
| `etl_test.ETLBusinessExceptions` | Table | Business-exception detection output | Inspect exception classification | Yes, if exception output is excluded |
| `dw_test.DimDate` | Table | Incremental dimension/fact mapping queries | Inspect date-key mapping | Only if warehouse mapping checks are excluded |
| `dw_test.DimCustomer` | Table | Incremental dimension/fact mapping queries | Inspect customer surrogate-key mapping | Only if warehouse mapping checks are excluded |
| `dw_test.DimCountry` | Table | Incremental dimension/fact mapping queries | Inspect country surrogate-key mapping | Only if warehouse mapping checks are excluded |
| `dw_test.DimProductService` | Table | Incremental dimension/fact mapping queries | Inspect product/service surrogate-key mapping | Only if warehouse mapping checks are excluded |
| `dw_test.FactRetailTransactions` | Table | Incremental fact-load and reprocessing output | Inspect loaded transaction results | Only if fact-output checks are excluded |
| `mart_test.vw_ETLRunMonitoring` | View | Manual preflight run-monitoring query | Inspect the intended mart run-monitoring result | Yes, if mart output review is excluded; no runtime-code consumer was found |
| `mart_test.vw_DataQualityMonitoring` | View | Manual preflight DQ-monitoring query | Inspect the intended mart DQ status result | Yes, if mart output review is excluded; no runtime-code consumer was found |
| `mart_test.vw_DailySalesSummary` | View | Manual preflight sales-summary query | Inspect daily mart aggregation output | Yes, if sales-summary review is excluded; no runtime-code consumer was found |
| `mart_test.vw_ProductSalesSummary` | View | Manual preflight product-summary query | Inspect product mart aggregation output | Yes, if sales-summary review is excluded; no runtime-code consumer was found |
| `mart_test.vw_CountrySalesSummary` | View | Manual preflight country-summary query | Inspect country mart aggregation output | Yes, if sales-summary review is excluded; no runtime-code consumer was found |
| `mart_test.vw_DataQualitySummary` | View | Manual preflight DQ-summary query | Inspect per-run mart rule aggregation | Yes, if mart DQ output review is excluded; no runtime-code consumer was found |

The TEST mart views are project outputs described by the architecture, but the repository has no consumer query for the read-only preflight account. The raw staging view also has no runtime-code consumer. Their inclusion is therefore a documented manual-review choice, not proof of minimum privilege. The account owner must approve those review queries or remove the corresponding objects from both lists in a reviewed follow-up. This change does not delete an object from the list based only on count.

## DBA approval and principal checks

The DBA provisions the server login through the organization's secure process. The SID literal in the plan script is only compared with `sys.server_principals.sid`; it does not establish who supplied it or prove approval. Before using the plan, the DBA must independently compare the login name, login type, enabled state, and exact SID with an approval record held outside the script/repository, then record that approval reference in the change record.

The plan generator stops for an unreplaced placeholder, NULL/mismatched SID, missing/disabled/wrong-type login, direct server role membership, unexpected explicit server permission, an existing database user, a second user mapped to the login SID, or a missing/unexpected allowlist object. It does not reuse an existing database user.

The generated plan now begins with `USE [DataQualityDB]`, then emits an `IF DB_NAME() <> N'DataQualityDB' THROW ...` guard before the generated `CREATE USER` or any `GRANT`. This makes the copied plan independent of the DBA's current SSMS database context. The source file still only prints that text; it does not execute it. The operation ID and external DBA approval evidence remain required.

The generated `CREATE USER` establishes the SID mapping with `FOR LOGIN`. The direct verifier separately checks server-login and database-user SIDs for equality. No SID check proves group membership or independent DBA approval.

## Provisioning lifecycle and stop states

Maintain the operation ID from plan generation in an approved DBA change record. The ID is an external evidence key; SQL Server permission rows do not store it.

1. **LOGIN_REVIEWED**: DBA approval record and enabled login SID have been independently reconciled. If not, stop.
2. **PLAN_ONLY**: Run the catalog-read plan generator. It prints the proposed `CREATE USER` and allowlist grants only. It makes no changes. If a database user already exists or state is unclear, stop for manual provenance review.
3. **USER_CREATED_PENDING_VERIFICATION**: DBA executes only the generated `CREATE USER`. Capture the after-create/before-grant snapshot. Do not use the account yet.
4. **DIRECT_VERIFICATION_FAILED / NOT VERIFIED**: Connect directly as the target login and run the verifier before grants. If it fails, issue no grants. A newly created user may inherit permissions through group membership; contain access under DBA change control and investigate. Do not automatically drop the user or login. Remove a user only after the operation record proves this operation created it and DBA review confirms no dependencies or ownership; otherwise stop for manual cleanup.
5. **DIRECT_VERIFICATION_PASSED_FOR_CURRENT_SESSION**: DBA applies only the generated object-level grants, while the permission-change window is controlled. The label applies to this connection only and does not establish external directory policy.
6. **GRANTS_PARTIAL / NOT VERIFIED**: If any grant fails or the before/after state differs unexpectedly, do not use the account. Do not rerun blindly. Compare snapshots and audit evidence; if ownership is uncertain, stop for manual DBA review.
7. **POST_GRANT_VERIFICATION_REQUIRED**: Reconnect directly as the target login, rerun the verifier, and capture the after-grant snapshot. Provisioning remains **NOT VERIFIED** until the direct check and external approval/audit record are reviewed. Neither successful `CREATE USER` nor successful `GRANT` statements alone means provisioning succeeded.

Permission changes and principal changes must be frozen or coordinated for the provisioning window. Capture a snapshot before the operation and after each stage. If another permission/principal change occurs, or the team cannot rule one out, the operation cannot claim ownership of new permission rows; stop and ask the DBA to resolve it.

## Two-part verification architecture

### DBA-side metadata/security audit

`sql/audit_preflight_readonly_metadata.sql` is a read-only DBA audit. It requires an independently authorized `sysadmin` session and `db_owner` visibility in `DataQualityDB`; it changes no principal, role, permission, or object. The DBA enters the approved SID, operation/evidence IDs, and retained `sys.login_token` / `sys.user_token` SID rows from the direct target session. Missing inputs stop as **NOT VERIFIED**.

The audit checks the target login enabled state and SID mapping, correlates the captured token principals to server/database principals, expands relevant role memberships, records relevant server/database permission rows, rejects unexpected role membership, permission grants, and ownership, and records the full non-system object inventory plus SQL Server's permission-class inventory. This includes principal-level `IMPERSONATE` grants in the raw permission evidence. Its `DBA_AUDIT_PASS` is only one evidence component; the DBA must retain all result sets with the operation ID and evidence IDs.

### Direct target-login verifier

`sql/verify_preflight_readonly_permissions.sql` must run in a direct connection as the target login. Supply the same `ProvisioningOperationID` printed by the plan generator. It checks `ORIGINAL_LOGIN()`, `SUSER_SNAME()`, `USER_NAME()`, `DB_NAME()`, SID mapping, login enabled state, token membership, role membership, and effective server/database/schema/object/column permissions in that session. It does not require `VIEW ANY DEFINITION` or database `VIEW DEFINITION`, and it does not use `EXECUTE AS`. Only reaching its final state output records `DIRECT_TARGET_CHECKS_PASS`; retain the identity, token, and object result sets as direct evidence.

The direct verifier enumerates every visible, non-system object in every non-system schema and checks object and column `SELECT` plus other effective object permissions. This includes `dbo` and arbitrary user-defined schemas, not just project schemas. Effective `SELECT` and column `SELECT` are accepted only for the exact 20-object TEST allowlist. Production objects and every other user object fail. All visible non-system schemas, including `dbo`, are checked for schema-level rights. SQL Server metadata visibility still means this account-side scan cannot prove that every ungranted, inaccessible catalog row was enumerated; that is why the separate DBA audit is mandatory.

| Securable class | Direct target-session check | DBA-side audit / limitation |
|---|---|---|
| SERVER / LOGIN / server roles | Effective server permissions and token-exposed role membership; identity/disabled state | Full catalog permission and role evidence for captured token principals; group-token evidence must be retained and correlated |
| DATABASE / USER / database roles | Effective database permissions, `IS_MEMBER`, and token-exposed role membership | SID-correlated principals, relevant role memberships, and permission rows |
| SCHEMA | All visible non-system schemas, including `dbo`; unknown or positive effective checks stop | DBA visibility is required to establish full schema inventory and ownership |
| OBJECT / COLUMN | All visible non-system objects across all non-system schemas; only allowlisted TEST `SELECT` is accepted | Full non-system object inventory and relevant permission catalog rows |
| TYPE / ASSEMBLY / XML SCHEMA COLLECTION | Not independently catalog-enumerated by target verifier | Permission-class inventory and relevant permission rows are included in DBA evidence; runtime catalog coverage must be reviewed |
| ENDPOINT, certificates/keys, service broker, credentials, availability groups, server roles and other special securables | Broad effective SERVER/DATABASE permissions are checked; per-instance catalog visibility is not claimed | Permission hierarchy is recorded and relevant grants for captured token principals are reviewed; unsupported or incomplete coverage is **NOT VERIFIED** |
| System schemas and system-shipped objects | Excluded from the user-object allowlist scan; system-scope permissions remain subject to effective SERVER/DATABASE checks | DBA audit records the permission-class inventory; it does not treat system objects as approved application objects |

The combined result is recorded outside SQL Server, keyed to one `ProvisioningOperationID`:

`OVERALL_PASS = (DBA_AUDIT_STATE == DBA_AUDIT_PASS) AND (DIRECT_TARGET_STATE == DIRECT_TARGET_CHECKS_PASS) AND (operation IDs match) AND (both complete evidence sets are retained and reviewed)`

Any missing, incomplete, mismatched, or failed component yields **NOT VERIFIED**. Token rows describe one authenticated session and are not an independent AD directory audit or a guarantee of future membership. Do not add broad metadata permissions or broad `DENY` statements to manufacture a pass.

## Rollback evidence and concurrency

Keep before/after snapshots outside the database in the approved change record, keyed by `ProvisioningOperationID`. For every captured permission row, include:

- snapshot stage (`BEFORE_CREATE`, `AFTER_CREATE_BEFORE_GRANT`, `AFTER_GRANT`), operation ID, UTC capture time, and capture principal;
- grantee name and SID;
- permission name and `state_desc`;
- securable class, schema, object name/object ID, and column name/minor ID when applicable;
- grantor name and SID.

Record an explicit empty result as evidence too. SQL Server's permission catalog does not provide this operation ID or a grant timestamp; the external record ties snapshots to the DBA-controlled operation. A catalog difference alone cannot distinguish this operation from a concurrent grant. Therefore, if the permission window was not controlled or another grantor may have changed the same principal/object, ownership is **UNKNOWN** and rollback stops for DBA review.

Rollback may revoke only the exact permission row proven new between the recorded snapshots, with matching grantee SID, securable, permission, state, grantor, and operation evidence. There is no blanket `REVOKE` or `DROP` script. Do not revoke prior/group grants or remove a pre-existing principal. If ownership, concurrency, object ownership, active sessions, or dependencies are unclear, make no automated change and have the DBA resolve it manually.

## Runtime boundary

Static tests validate guard structure and list alignment only. They do not execute T-SQL or establish SQL Server permission semantics, current AD group membership, metadata visibility, or a successful direct connection. No SQL Server connection, SQL execution, ETL, integration test, `.env` change, or Windows ACL operation is part of this work. Do not label the account **SAFE TO PROVISION** or **SAFE TO EXECUTE** without runtime evidence and DBA sign-off.

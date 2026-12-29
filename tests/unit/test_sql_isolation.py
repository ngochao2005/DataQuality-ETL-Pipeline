from pathlib import Path
import re

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[2]
TEST_SETUP = PROJECT_ROOT / "sql" / "test_setup.sql"
TEST_FACT_MIGRATION = (
    PROJECT_ROOT / "sql" / "migrations" / "test_add_fact_transaction_type_check.sql"
)
CI_WORKFLOW = PROJECT_ROOT / ".github" / "workflows" / "ci.yml"


def _without_sql_comments(script: str) -> str:
    script = re.sub(r"/\*.*?\*/", "", script, flags=re.DOTALL)
    return re.sub(r"--[^\r\n]*", "", script)


def _approved_objects(script: str) -> set[tuple[str, str]]:
    values = script.split("INSERT INTO @ApprovedObjects VALUES", maxsplit=1)[1]
    values = values.split(";", maxsplit=1)[0]
    return set(re.findall(r"\(N'([^']+)',N'([^']+)'\)", values))


def test_test_setup_targets_only_test_schemas():
    sql = TEST_SETUP.read_text(encoding="utf-8")

    assert "USE [DataQualityDB]" in sql
    assert "DB_NAME() <> N'DataQualityDB'" in sql

    production_references = re.findall(
        r"\b(?:staging|etl|dw|mart)\.(?:[A-Za-z_][A-Za-z0-9_]*)",
        sql,
        flags=re.IGNORECASE,
    )

    assert production_references == []


def test_test_fact_check_migration_is_idempotent_and_data_preserving():
    migration = TEST_FACT_MIGRATION.read_text(encoding="utf-8")
    setup = TEST_SETUP.read_text(encoding="utf-8")
    executable = _without_sql_comments(migration)
    normalized_migration = re.sub(r"\s+", " ", executable).upper()
    normalized_setup = re.sub(r"\s+", " ", _without_sql_comments(setup)).upper()

    assert "USE [DATAQUALITYDB]" in normalized_migration
    assert "DB_NAME() <> N'DATAQUALITYDB'" in normalized_migration
    assert "IF NOT EXISTS ( SELECT 1 FROM SYS.CHECK_CONSTRAINTS" in normalized_migration
    assert "TRANSACTIONTYPE NOT IN" in normalized_migration
    assert "WITH CHECK ADD CONSTRAINT CK_FACTRETAILTEST_TRANSACTIONTYPE" in normalized_migration
    assert "THROW 50022" in normalized_migration
    assert "DELETE FROM" not in normalized_migration
    assert "UPDATE " not in normalized_migration
    assert "INSERT INTO" not in normalized_migration
    assert "DW.FACTRETAILTRANSACTIONS" not in normalized_migration
    assert "CK_FACTRETAILTEST_TRANSACTIONTYPE CHECK (TRANSACTIONTYPE IN" in normalized_setup
    assert "TRANSACTIONTYPE NOT IN" in normalized_setup


def test_ci_and_test_setup_do_not_reference_destructive_sql_scripts():
    ci = CI_WORKFLOW.read_text(encoding="utf-8")
    sql = TEST_SETUP.read_text(encoding="utf-8")

    assert "production_setup.sql" not in ci.lower()
    assert "full_sql.sql" not in ci.lower()
    assert "production_setup.sql" not in sql
    assert "Full_SQL.sql" not in sql


def test_integration_tests_do_not_contain_fixed_etl_run_ids():
    integration_dir = PROJECT_ROOT / "tests" / "integration"

    for test_file in integration_dir.glob("*.py"):
        source = test_file.read_text(encoding="utf-8")
        assert "ETL_RUN_ID =" not in source
        assert "SECOND_RUN_ID =" not in source


def test_integration_autouse_guard_requires_test_database_and_non_dbo_user():
    guard = (PROJECT_ROOT / "tests" / "integration" / "conftest.py").read_text(
        encoding="utf-8"
    )
    normalized = re.sub(r"\s+", " ", guard).upper()

    assert "RUN_INTEGRATION_TESTS" in normalized
    assert "PIPELINE_ENV" in normalized
    assert "ALLOW_PRODUCTION" in normalized
    assert "SELECT DB_NAME() AS DATABASENAME, USER_NAME() AS DATABASEUSER" in normalized
    assert '== "DBO"' in normalized
    assert "DataQualityDB" in guard


def test_integration_cleanup_is_run_id_scoped():
    conftest = (PROJECT_ROOT / "tests" / "conftest.py").read_text(
        encoding="utf-8"
    )

    assert "DELETE FROM" in conftest
    assert "WHERE ETLRunID = :run_id" in conftest
    assert "DELETE FROM staging_test.RawRetailTransactions" in conftest
    assert "WHERE SourceFileID = :source_id" in conftest
    assert "AND ETLRunID = :run_id" in conftest
    assert "TRUNCATE" not in conftest.upper()


def test_cleanup_correction_delete_uses_exact_correction_id():
    conftest = (PROJECT_ROOT / "tests" / "conftest.py").read_text(
        encoding="utf-8"
    )

    assert (
        "DELETE FROM etl_test.ETLRejectCorrections"
        in conftest
    )
    assert "WHERE CorrectionID = :correction_id" in conftest


def test_cleanup_catches_unregistered_correction_only_for_owned_run():
    conftest = (PROJECT_ROOT / "tests" / "conftest.py").read_text(
        encoding="utf-8"
    )
    cleanup_loop = conftest.split("for run_id in cleanup_runs:", 1)[1]
    correction_cleanup = cleanup_loop.split(
        "DELETE FROM dw_test.FactRetailTransactions",
        1,
    )[0]

    assert "DELETE C" in correction_cleanup
    assert "etl_test.ETLRejectCorrections AS C" in correction_cleanup
    assert "etl_test.ETLRejectRecords AS R" in correction_cleanup
    assert "R.RejectRecordID = C.RejectRecordID" in correction_cleanup
    assert "WHERE R.ETLRunID = :run_id" in correction_cleanup


def test_cleanup_delete_order_respects_reject_and_staging_dependencies():
    conftest = (PROJECT_ROOT / "tests" / "conftest.py").read_text(
        encoding="utf-8"
    )

    correction_position = conftest.index(
        "DELETE FROM etl_test.ETLRejectCorrections"
    )
    fact_position = conftest.index(
        "DELETE FROM dw_test.FactRetailTransactions"
    )
    reject_position = conftest.index(
        "DELETE FROM etl_test.ETLRejectRecords\n"
        "                    WHERE ETLRunID = :run_id"
    )
    staging_position = conftest.index(
        "DELETE FROM staging_test.RawRetailTransactions"
    )
    source_position = conftest.index(
        "WHERE SourceFileID = :source_id"
    )
    log_position = conftest.index(
        "DELETE FROM etl_test.ETLExecutionLog"
    )

    assert correction_position < fact_position
    assert fact_position < reject_position
    assert reject_position < staging_position
    assert staging_position < source_position
    assert source_position < log_position


def test_fixture_registration_precedes_database_insert_cleanup():
    fact = (
        PROJECT_ROOT
        / "tests"
        / "integration"
        / "test_incremental_fact_load.py"
    ).read_text(encoding="utf-8")
    reprocessing = (
        PROJECT_ROOT
        / "tests"
        / "integration"
        / "test_reprocessing_outcomes.py"
    ).read_text(encoding="utf-8")

    assert 'on_created=cleanup_owned_test_rows["register_run"]' in fact
    assert 'on_created=cleanup_owned_test_rows["register_source_ids"]' in fact
    assert 'cleanup_owned_test_rows["register_raw_ids"](*raw_ids)' in fact
    assert 'on_created=cleanup_owned_test_rows["register_run"]' in reprocessing
    assert 'on_created=cleanup_owned_test_rows["register_source_ids"]' in reprocessing
    assert 'on_created=cleanup_owned_test_rows["register_correction_ids"]' in reprocessing
    assert 'on_run_created=cleanup_owned_test_rows["register_run"]' in reprocessing


def test_integration_cleanup_delete_order_respects_foreign_keys():
    conftest = (PROJECT_ROOT / "tests" / "conftest.py").read_text(
        encoding="utf-8"
    )

    correction_by_id_position = conftest.index(
        "DELETE FROM etl_test.ETLRejectCorrections\n"
        "                    WHERE CorrectionID = :correction_id"
    )
    correction_by_owned_raw_position = conftest.index(
        "DELETE C\n"
        "                    FROM etl_test.ETLRejectCorrections AS C\n"
        "                    INNER JOIN etl_test.ETLRejectRecords AS R\n"
        "                        ON R.RejectRecordID = C.RejectRecordID\n"
        "                    WHERE R.RawRecordID = :raw_record_id"
    )
    reject_by_owned_raw_position = conftest.index(
        "DELETE FROM etl_test.ETLRejectRecords\n"
        "                    WHERE RawRecordID = :raw_record_id"
    )
    fact_by_run_position = conftest.index(
        "DELETE FROM dw_test.FactRetailTransactions"
    )
    reject_by_run_position = conftest.index(
        "DELETE FROM etl_test.ETLRejectRecords\n"
        "                    WHERE ETLRunID = :run_id"
    )
    staging_position = conftest.index(
        "DELETE FROM staging_test.RawRetailTransactions"
    )

    assert correction_by_id_position < correction_by_owned_raw_position
    assert correction_by_owned_raw_position < reject_by_owned_raw_position
    assert reject_by_owned_raw_position < fact_by_run_position
    assert fact_by_run_position < reject_by_run_position < staging_position
    assert conftest.index("# Delete all logs after all reject rows") < conftest.rindex(
        "DELETE FROM etl_test.ETLExecutionLog"
    )
    assert "DELETE FROM etl_test.ETLSourceFiles\n                    WHERE ETLRunID = :run_id" in conftest
    assert "with engine.begin() as connection:" in conftest


def test_cleanup_removes_cross_run_rejects_only_for_registered_raw_ids():
    conftest = (PROJECT_ROOT / "tests" / "conftest.py").read_text(
        encoding="utf-8"
    )

    cleanup = conftest.split("def cleanup_owned_test_rows():", 1)[1].split(
        "@pytest.fixture", 1
    )[0]
    assert "for raw_id in cleanup_raw_ids:" in cleanup
    assert "WHERE R.RawRecordID = :raw_record_id" in cleanup
    assert "WHERE RawRecordID = :raw_record_id" in cleanup
    assert '{"raw_record_id": raw_id}' in cleanup
    assert "DELETE FROM etl_test.ETLRejectRecords\n                    WHERE ETLRunID = :run_id" in cleanup


def test_integration_cleanup_has_no_production_delete_targets():
    conftest = (PROJECT_ROOT / "tests" / "conftest.py").read_text(
        encoding="utf-8"
    )

    assert "DELETE FROM staging." not in conftest
    assert "DELETE FROM etl." not in conftest
    assert "DELETE FROM dw." not in conftest
    assert "DELETE FROM mart." not in conftest


def test_dimension_tables_are_not_broadly_deleted_by_cleanup():
    conftest = (PROJECT_ROOT / "tests" / "conftest.py").read_text(
        encoding="utf-8"
    )

    for dimension in (
        "dw_test.DimDate",
        "dw_test.DimCustomer",
        "dw_test.DimCountry",
        "dw_test.DimProductService",
    ):
        assert f"DELETE FROM {dimension}" not in conftest


def test_cleanup_owner_requires_explicit_run_id(cleanup_owned_test_rows):
    with pytest.raises(RuntimeError, match="non-empty ETLRunID"):
        cleanup_owned_test_rows["register_run"]("")

    assert cleanup_owned_test_rows["run_ids"]() == ()


def test_readonly_provisioning_fails_closed_and_only_prints_plan():
    script = (
        PROJECT_ROOT
        / "sql"
        / "create_preflight_readonly_user.sql"
    ).read_text(encoding="utf-8")

    executable = _without_sql_comments(script)
    executable_without_strings = re.sub(r"N?'(?:''|[^'])*'", "''", executable)

    assert "REVIEW-ONLY PLAN GENERATOR" in script
    assert "@DbaApprovedLoginSid varbinary(85) = NULL" in script
    assert "@DbaApprovedLoginSid IS NULL" in script
    assert "sid=@DbaApprovedLoginSid" in script
    assert "is_disabled=0" in script
    assert "sys.server_role_members" in script
    assert "sys.server_permissions" in script
    assert "sys.database_principals WHERE name=@UserName" in script
    assert "PLAN ONLY — NOT PROVISIONED" in script
    assert "ProvisioningOperationID" in script
    assert re.search(r"\bCREATE\s+USER\b", executable_without_strings, re.I) is None
    assert re.search(r"\bGRANT\s+SELECT\b", executable_without_strings, re.I) is None
    assert re.search(r"\bDROP\s+(?:USER|LOGIN)\b|\bREVOKE\b", executable_without_strings, re.I) is None


def test_readonly_generated_plan_selects_database_and_guards_context():
    script = (
        PROJECT_ROOT
        / "sql"
        / "create_preflight_readonly_user.sql"
    ).read_text(encoding="utf-8")

    plan_builder = script.split("SET @Plan=", maxsplit=1)[1].split(";\nSELECT @ProvisioningOperationID", maxsplit=1)[0]
    assert "USE [DataQualityDB]" in plan_builder
    assert "IF DB_NAME() <> N''DataQualityDB''" in plan_builder
    assert "THROW 51020" in plan_builder
    assert plan_builder.index("USE [DataQualityDB]") < plan_builder.index("IF DB_NAME()")
    assert plan_builder.index("IF DB_NAME()") < plan_builder.index("CREATE USER")


def test_target_verifier_needs_no_broad_metadata_permissions():
    script = (
        PROJECT_ROOT
        / "sql"
        / "verify_preflight_readonly_permissions.sql"
    ).read_text(encoding="utf-8")
    executable = _without_sql_comments(script).upper()

    assert "VIEW ANY DEFINITION" not in executable
    assert "VIEW DEFINITION" not in executable
    assert "HAS_PERMS_BY_NAME" in executable
    assert "SYS.FN_MY_PERMISSIONS" in executable


def test_dba_audit_fails_closed_when_metadata_or_evidence_is_incomplete():
    audit = (
        PROJECT_ROOT
        / "sql"
        / "audit_preflight_readonly_metadata.sql"
    ).read_text(encoding="utf-8")
    executable = _without_sql_comments(audit)

    assert "IS_SRVROLEMEMBER(N'sysadmin')" in executable
    assert "IS_MEMBER(N'db_owner')" in executable
    assert "@TokenPrincipals" in executable
    assert "@DirectVerifierEvidenceID" in executable
    assert "@TokenEvidenceID" in executable
    assert "N'NOT VERIFIED' AS DbaAuditState" in executable
    assert "THROW 53002" in executable
    assert "THROW 53003" in executable
    assert "sys.database_permissions" in executable
    assert "sys.server_permissions" in executable
    assert "sys.database_role_members" in executable
    assert "sys.server_role_members" in executable


def test_combined_readonly_verification_requires_both_retained_evidence_sets():
    docs = (
        PROJECT_ROOT
        / "docs"
        / "preflight_readonly_account_setup.md"
    ).read_text(encoding="utf-8")

    assert "DBA_AUDIT_STATE == DBA_AUDIT_PASS" in docs
    assert "DIRECT_TARGET_STATE == DIRECT_TARGET_CHECKS_PASS" in docs
    assert "operation IDs match" in docs
    assert "both complete evidence sets are retained and reviewed" in docs
    assert "Any missing, incomplete, mismatched, or failed component yields **NOT VERIFIED**" in docs


def test_readonly_verifier_checks_principal_impersonation_permissions():
    script = (
        PROJECT_ROOT
        / "sql"
        / "audit_preflight_readonly_metadata.sql"
    ).read_text(encoding="utf-8")

    assert "sys.database_permissions" in script
    assert "master.sys.server_permissions" in script
    assert "sys.fn_builtin_permissions(DEFAULT)" in script
    assert "permission_name" in script


def test_readonly_verification_requires_direct_target_login_and_sid_mapping():
    script = (
        PROJECT_ROOT
        / "sql"
        / "verify_preflight_readonly_permissions.sql"
    ).read_text(encoding="utf-8")

    assert "PREPARED / NOT EXECUTED" in script
    assert "DB_NAME() AS CurrentDatabase" in script
    assert "ORIGINAL_LOGIN() AS OriginalLogin" in script
    assert "SUSER_SNAME() AS CurrentLogin" in script
    assert "USER_NAME() AS DatabaseUser" in script
    assert "@OriginalLogin <> @LoginName" in script
    assert "@LoginSid<>@UserSid" in script
    assert "is_disabled" in script
    assert "sys.login_token" in script
    assert "NOT VERIFIED" in script


def test_readonly_verification_checks_effective_permissions_in_all_schemas():
    script = (
        PROJECT_ROOT
        / "sql"
        / "verify_preflight_readonly_permissions.sql"
    ).read_text(encoding="utf-8")

    assert "sys.login_token" in script
    assert "sys.user_token" in script
    assert "sys.database_role_members" in script
    assert "fn_my_permissions" in script
    assert "HAS_PERMS_BY_NAME" in script
    assert "HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'SELECT') IS NULL" in script
    assert "HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'SELECT')=1" in script
    assert "THROW 52015" in script
    assert "THROW 52016" in script


def test_readonly_verifier_rejects_effective_test_select_outside_allowlist():
    script = (
        PROJECT_ROOT
        / "sql"
        / "verify_preflight_readonly_permissions.sql"
    ).read_text(encoding="utf-8")

    guard_start = script.index("IF EXISTS (\n    SELECT 1 FROM @ObservedObjects o\n    WHERE o.EffectiveSelect=1")
    guard_end = script.index("THROW 52022", guard_start)
    guard = script[guard_start:guard_end]

    assert "o.EffectiveSelect=1" in guard
    assert "NOT EXISTS" in guard
    assert "@ApprovedObjects" in guard
    assert "THROW 52022" in script
    assert "EffectiveSelect IS NULL" in script
    assert "SchemaName IN" not in guard


def test_readonly_verifier_scans_dbo_and_arbitrary_user_schemas():
    script = (
        PROJECT_ROOT
        / "sql"
        / "verify_preflight_readonly_permissions.sql"
    ).read_text(encoding="utf-8")
    docs = (
        PROJECT_ROOT
        / "docs"
        / "preflight_readonly_account_setup.md"
    ).read_text(encoding="utf-8")

    assert "SELECT name FROM sys.schemas WHERE name NOT IN (N'sys',N'INFORMATION_SCHEMA')" in script
    assert "AND s.name NOT IN (N'sys',N'INFORMATION_SCHEMA')" in script
    assert "This includes `dbo` and arbitrary user-defined schemas" in docs
    assert "including `dbo`" in docs


@pytest.mark.parametrize(
    ("schema_name", "object_name"),
    [("dbo", "UnapprovedRetailView"), ("customer_ext", "CustomerExport")],
)
def test_select_outside_project_schema_allowlist_is_rejected(schema_name, object_name):
    script = (
        PROJECT_ROOT
        / "sql"
        / "verify_preflight_readonly_permissions.sql"
    ).read_text(encoding="utf-8")
    approved = _approved_objects(script)
    guard_start = script.index("IF EXISTS (\n    SELECT 1 FROM @ObservedObjects o\n    WHERE o.EffectiveSelect=1")
    guard_end = script.index("THROW 52022", guard_start)
    guard = script[guard_start:guard_end]

    assert (schema_name, object_name) not in approved
    assert "o.EffectiveSelect=1" in guard
    assert "a.SchemaName=o.SchemaName AND a.ObjectName=o.ObjectName" in guard
    assert "NOT EXISTS" in guard
    assert "SchemaName IN" not in guard
    assert "THROW 52022" in script


def test_readonly_verifier_rejects_column_select_outside_any_allowlisted_schema():
    script = (
        PROJECT_ROOT
        / "sql"
        / "verify_preflight_readonly_permissions.sql"
    ).read_text(encoding="utf-8")
    guard_start = script.index("IF EXISTS (\n    SELECT 1 FROM @ObservedColumns c")
    guard_end = script.index("THROW 52026", guard_start)
    guard = script[guard_start:guard_end]

    assert "c.EffectiveSelect=1" in guard
    assert "NOT EXISTS" in guard
    assert "@ApprovedObjects" in guard
    assert "SchemaName IN" not in guard
    assert "THROW 52026" in script


def test_verification_scripts_do_not_mutate_permissions_or_use_execute_as():
    paths = (
        PROJECT_ROOT / "sql" / "audit_preflight_readonly_metadata.sql",
        PROJECT_ROOT / "sql" / "verify_preflight_readonly_permissions.sql",
    )
    forbidden = re.compile(
        r"\b(?:CREATE\s+USER|GRANT|DENY|REVOKE|DROP|ALTER)\b", re.I
    )
    execute_as = re.compile(r"\bEXECUTE\s+AS\b", re.I)

    for path in paths:
        executable = _without_sql_comments(path.read_text(encoding="utf-8"))
        executable_without_strings = re.sub(r"N?'(?:''|[^'])*'", "''", executable)
        assert forbidden.search(executable_without_strings) is None
        assert execute_as.search(executable) is None


def test_readonly_verifier_rejects_inherited_roles_and_datareader():
    script = (
        PROJECT_ROOT
        / "sql"
        / "verify_preflight_readonly_permissions.sql"
    ).read_text(encoding="utf-8")

    assert "JOIN sys.login_token token_principal" in script
    assert "JOIN sys.user_token token_principal" in script
    assert "WHERE type=N'WINDOWS GROUP'" in script
    assert "sys.server_role_members" in script
    assert "sys.database_role_members" in script
    assert "role_principal.name<>N'public'" in script
    for role in ("db_datareader", "db_datawriter", "db_owner", "db_ddladmin"):
        assert f"IS_MEMBER(N'{role}')" in script


def test_readonly_verifier_checks_column_level_select_and_unknown_results():
    script = (
        PROJECT_ROOT
        / "sql"
        / "verify_preflight_readonly_permissions.sql"
    ).read_text(encoding="utf-8")

    assert "sys.columns c" in script
    assert "'SELECT',c.name,'COLUMN'" in script
    assert "FROM @ObservedColumns WHERE EffectiveSelect IS NULL" in script
    assert "THROW 52025" in script
    assert "THROW 52026" in script


def test_readonly_account_does_not_grant_datareader_or_view_definition():
    script = (
        PROJECT_ROOT
        / "sql"
        / "create_preflight_readonly_user.sql"
    ).read_text(encoding="utf-8")

    upper = script.upper()

    assert "ALTER ROLE" not in upper
    assert "ADD MEMBER" not in upper
    assert "GRANT DB_DATAREADER TO" not in upper
    assert "GRANT VIEW DEFINITION TO" not in upper
    assert "SP_ADDROLEMEMBER" not in upper


def test_readonly_verification_checks_production_effective_permissions():
    script = (
        PROJECT_ROOT
        / "sql"
        / "verify_preflight_readonly_permissions.sql"
    ).read_text(encoding="utf-8")

    assert "'staging'" in script
    assert "'etl'" in script
    assert "'dw'" in script
    assert "'mart'" in script
    assert "THROW 52021" in script
    assert "THROW 52023" in script
    assert "THROW 52027" in script
    assert "sys.fn_my_permissions" in script


def test_readonly_verification_distinguishes_direct_connection_from_execute_as():
    script = (
        PROJECT_ROOT
        / "sql"
        / "verify_preflight_readonly_permissions.sql"
    ).read_text(encoding="utf-8")

    executable = _without_sql_comments(script)
    assert "MANDATORY: connect directly" in script
    assert re.search(r"\bEXECUTE\s+AS\b", executable, re.I) is None
    assert "ORIGINAL_LOGIN()" in executable
    assert "SUSER_SNAME()" in executable
    assert "USER_NAME()" in executable


def test_readonly_grants_use_only_explicit_allowlist_and_no_automatic_rollback():
    creation = (
        PROJECT_ROOT
        / "sql"
        / "create_preflight_readonly_user.sql"
    ).read_text(encoding="utf-8")

    executable = _without_sql_comments(creation)
    executable_without_strings = re.sub(r"N?'(?:''|[^'])*'", "''", executable)
    assert "@ApprovedObjects" in creation
    assert "PLAN ONLY — NOT PROVISIONED" in creation
    assert re.search(r"\bREVOKE\b|\bDROP\s+(?:USER|LOGIN)\b", executable_without_strings, re.I) is None


def test_readonly_allowlist_is_explicit_and_matches_test_setup_objects():
    creation = (
        PROJECT_ROOT
        / "sql"
        / "create_preflight_readonly_user.sql"
    ).read_text(encoding="utf-8")
    verifier = (
        PROJECT_ROOT
        / "sql"
        / "verify_preflight_readonly_permissions.sql"
    ).read_text(encoding="utf-8")
    test_setup = TEST_SETUP.read_text(encoding="utf-8")
    expected = {
        ("staging_test", "RawRetailTransactions"),
        ("staging_test", "vw_TestRawRetailTransactions"),
        ("etl_test", "ETLExecutionLog"),
        ("etl_test", "ETLSourceFiles"),
        ("etl_test", "ETLDataQualityResults"),
        ("etl_test", "ETLRejectRecords"),
        ("etl_test", "ETLRejectCorrections"),
        ("etl_test", "ETLDuplicateRecords"),
        ("etl_test", "ETLBusinessExceptions"),
        ("dw_test", "DimDate"),
        ("dw_test", "DimCustomer"),
        ("dw_test", "DimCountry"),
        ("dw_test", "DimProductService"),
        ("dw_test", "FactRetailTransactions"),
        ("mart_test", "vw_ETLRunMonitoring"),
        ("mart_test", "vw_DataQualityMonitoring"),
        ("mart_test", "vw_DailySalesSummary"),
        ("mart_test", "vw_ProductSalesSummary"),
        ("mart_test", "vw_CountrySalesSummary"),
        ("mart_test", "vw_DataQualitySummary"),
    }
    declared_objects = {
        (schema, name)
        for schema, name in re.findall(
            r"CREATE\s+(?:TABLE|VIEW)\s+(staging_test|etl_test|dw_test|mart_test)\.([A-Za-z_][A-Za-z0-9_]*)",
            test_setup,
            flags=re.IGNORECASE,
        )
    }

    assert len(expected) == 20
    assert _approved_objects(creation) == expected
    assert _approved_objects(verifier) == expected
    assert expected <= declared_objects
    assert "p.permission_name<>N'SELECT' OR NOT EXISTS" in verifier
    assert "Effective SELECT exists outside the approved 20-object TEST allowlist" in verifier


def test_readonly_lifecycle_and_rollback_require_external_operation_evidence():
    creation = (
        PROJECT_ROOT
        / "sql"
        / "create_preflight_readonly_user.sql"
    ).read_text(encoding="utf-8")
    docs = (
        PROJECT_ROOT
        / "docs"
        / "preflight_readonly_account_setup.md"
    ).read_text(encoding="utf-8")

    assert "USER_CREATED_PENDING_VERIFICATION" in docs
    assert "DIRECT_VERIFICATION_FAILED / NOT VERIFIED" in docs
    assert "GRANTS_PARTIAL / NOT VERIFIED" in docs
    assert "POST_GRANT_VERIFICATION_REQUIRED" in docs
    assert "grantee name and sid" in docs.lower()
    assert "permission name and `state_desc`" in docs
    assert "grantor name and sid" in docs.lower()
    assert "ProvisioningOperationID" in docs
    assert "UTC capture time" in docs
    assert "another grantor may have changed" in docs
    assert "ownership is **UNKNOWN**" in docs
    assert "no blanket `revoke` or `drop`" in docs.lower()
    assert "does not establish who supplied it or prove approval" in docs
    assert "not an independent AD directory audit" in docs
    assert "No CREATE USER or GRANT was executed" in creation


def test_reprocessing_supports_injected_run_id():
    source = (
        PROJECT_ROOT
        / "src"
        / "reprocess_rejected_records.py"
    ).read_text(encoding="utf-8")

    assert "etl_run_id: str | None = None" in source
    assert "reject_record_ids: Iterable[int] | None = None" in source
    assert '"etl_run_id": etl_run_id' in source
    assert "return str(uuid.UUID(str(etl_run_id)))" in source
    assert "reject_record_ids is required" in source


def test_reprocessing_fixture_registers_run_before_execution():
    source = (
        PROJECT_ROOT
        / "tests"
        / "integration"
        / "test_reprocessing_outcomes.py"
    ).read_text(encoding="utf-8")

    assert 'on_run_created=cleanup_owned_test_rows["register_run"]' in source
    reprocessor = (
        PROJECT_ROOT / "src" / "reprocess_rejected_records.py"
    ).read_text(encoding="utf-8")
    function = reprocessor.split("def reprocess_rejected_records(", 1)[1]
    assert function.index("INSERT INTO {LOG_TABLE}") < function.index(
        "on_run_created(etl_run_id)"
    )
    assert function.index("on_run_created(etl_run_id)") < function.index(
        "try:\n        with engine.begin() as connection:"
    )


def test_idempotency_fixture_creates_explicit_duplicate_row():
    source = (
        PROJECT_ROOT
        / "tests"
        / "integration"
        / "test_incremental_idempotency.py"
    ).read_text(encoding="utf-8")

    assert "run_duplicate_detection(first_run_id)" in source
    assert "SELECT COUNT_BIG(*)" in source
    assert "ETLDuplicateRecords" in source

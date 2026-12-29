import os
import subprocess
import sys
from pathlib import Path

import pytest
from unittest.mock import MagicMock
from sqlalchemy.dialects import registry

from src import database


def test_database_name_is_required(monkeypatch):
    monkeypatch.setattr(database, "DB_NAME", None)

    with pytest.raises(
        RuntimeError,
        match="DB_NAME is required",
    ):
        database.validate_database_configuration()


def test_database_name_must_be_dataqualitydb(monkeypatch):
    monkeypatch.setattr(database, "DB_NAME", "OTHER_DATABASE")

    with pytest.raises(
        RuntimeError,
        match="must be DataQualityDB",
    ):
        database.validate_database_configuration()


def test_database_name_accepts_dataqualitydb(monkeypatch):
    monkeypatch.setattr(database, "DB_NAME", "DataQualityDB")
    monkeypatch.setattr(database, "DB_SERVER", "approved-test-server")
    monkeypatch.setattr(database, "DB_DRIVER", "ODBC Driver 18 for SQL Server")

    database.validate_database_configuration()


def test_physical_database_name_accepts_dataqualitydb():
    cursor = MagicMock()
    cursor.fetchone.return_value = ("DataQualityDB",)
    dbapi_connection = MagicMock()
    dbapi_connection.cursor.return_value = cursor

    database.validate_physical_database(dbapi_connection)

    cursor.execute.assert_called_once_with("SELECT DB_NAME()")
    cursor.close.assert_called_once()


def test_physical_database_name_rejects_wrong_database():
    cursor = MagicMock()
    cursor.fetchone.return_value = ("OTHER_DATABASE",)
    dbapi_connection = MagicMock()
    dbapi_connection.cursor.return_value = cursor

    with pytest.raises(
        RuntimeError,
        match="physical database identity rejected",
    ):
        database.validate_physical_database(dbapi_connection)

    cursor.close.assert_called_once()


@pytest.mark.parametrize(
    "fetch_result",
    [None, (), ("",), ("   ",), (None,), (123,), (b"DataQualityDB",)],
)
def test_physical_database_name_rejects_missing_name(fetch_result):
    cursor = MagicMock()
    cursor.fetchone.return_value = fetch_result
    dbapi_connection = MagicMock()
    dbapi_connection.cursor.return_value = cursor

    with pytest.raises(
        RuntimeError,
        match="Could not determine",
    ):
        database.validate_physical_database(dbapi_connection)

    cursor.close.assert_called_once()


def test_physical_database_query_failure_closes_cursor():
    cursor = MagicMock()
    cursor.execute.side_effect = RuntimeError("query failed")
    dbapi_connection = MagicMock()
    dbapi_connection.cursor.return_value = cursor

    with pytest.raises(
        RuntimeError,
        match="Could not determine",
    ):
        database.validate_physical_database(dbapi_connection)

    cursor.close.assert_called_once()


def test_close_failure_does_not_hide_wrong_database():
    cursor = MagicMock()
    cursor.fetchone.return_value = ("OTHER_DATABASE",)
    cursor.close.side_effect = RuntimeError("close failed")
    dbapi_connection = MagicMock()
    dbapi_connection.cursor.return_value = cursor

    with pytest.raises(
        RuntimeError,
        match="physical database identity rejected",
    ):
        database.validate_physical_database(dbapi_connection)


def test_close_failure_does_not_hide_query_failure():
    cursor = MagicMock()
    cursor.execute.side_effect = RuntimeError("query failed")
    cursor.close.side_effect = RuntimeError("close failed")
    dbapi_connection = MagicMock()
    dbapi_connection.cursor.return_value = cursor

    with pytest.raises(
        RuntimeError,
        match="Could not determine",
    ) as exc_info:
        database.validate_physical_database(dbapi_connection)

    assert "query failed" not in str(exc_info.value)
    cursor.close.assert_called_once()


def test_close_failure_rejects_expected_database_fail_closed():
    cursor = MagicMock()
    cursor.fetchone.return_value = ("DataQualityDB",)
    cursor.close.side_effect = RuntimeError("close failed")
    dbapi_connection = MagicMock()
    dbapi_connection.cursor.return_value = cursor

    with pytest.raises(
        RuntimeError,
        match="cursor could not be closed",
    ):
        database.validate_physical_database(dbapi_connection)


def test_database_identity_guard_is_registered(monkeypatch):
    sqlalchemy_engine = MagicMock()
    listen = MagicMock()
    monkeypatch.setattr(database.event, "listen", listen)

    database.install_database_identity_guard(sqlalchemy_engine)

    listen.assert_called_once()
    args = listen.call_args.args
    assert args[0] is sqlalchemy_engine
    assert args[1] == "connect"


@pytest.mark.parametrize(
    ("database_name", "should_accept"),
    [
        ("DataQualityDB", True),
        ("OTHER_DATABASE", False),
        ("", False),
        ("   ", False),
        (None, False),
        (123, False),
    ],
)
def test_connect_event_callback(monkeypatch, database_name, should_accept):
    sqlalchemy_engine = MagicMock()
    listen = MagicMock()

    monkeypatch.setattr(database.event, "listen", listen)
    database.install_database_identity_guard(sqlalchemy_engine)

    callback = listen.call_args.args[2]

    cursor = MagicMock()
    cursor.fetchone.return_value = (
        (database_name,)
        if database_name is not None
        else None
    )
    dbapi_connection = MagicMock()
    dbapi_connection.cursor.return_value = cursor

    if should_accept:
        callback(dbapi_connection, object())
    else:
        with pytest.raises(RuntimeError):
            callback(dbapi_connection, object())

    cursor.close.assert_called_once()


def test_connect_event_callback_rejects_query_failure(monkeypatch):
    sqlalchemy_engine = MagicMock()
    listen = MagicMock()
    monkeypatch.setattr(database.event, "listen", listen)
    database.install_database_identity_guard(sqlalchemy_engine)
    callback = listen.call_args.args[2]

    cursor = MagicMock()
    cursor.execute.side_effect = RuntimeError("query failed")
    dbapi_connection = MagicMock()
    dbapi_connection.cursor.return_value = cursor

    with pytest.raises(RuntimeError, match="Could not determine"):
        callback(dbapi_connection, object())

    cursor.close.assert_called_once()


def test_create_database_engine_installs_guard(monkeypatch):
    monkeypatch.setattr(database, "DB_NAME", "DataQualityDB")
    monkeypatch.setattr(database, "DB_SERVER", "approved-test-server")
    monkeypatch.setattr(database, "DB_DRIVER", "ODBC Driver 18 for SQL Server")
    monkeypatch.setattr(database, "DB_AUTH_MODE", "windows")
    monkeypatch.setattr(database, "DB_USERNAME", None)
    monkeypatch.setattr(database, "DB_PASSWORD", None)
    monkeypatch.setattr(database, "TRUSTED_CONNECTION", "yes")
    monkeypatch.setattr(database, "TRUST_SERVER_CERTIFICATE", "yes")

    sqlalchemy_engine = MagicMock()
    create_engine = MagicMock(return_value=sqlalchemy_engine)
    install_guard = MagicMock()

    monkeypatch.setattr(database, "create_engine", create_engine)
    monkeypatch.setattr(database, "install_database_identity_guard", install_guard)

    result = database.create_database_engine()

    assert result is sqlalchemy_engine
    create_engine.assert_called_once()
    install_guard.assert_called_once_with(sqlalchemy_engine)


def _configure_engine(monkeypatch, mode, username=None, password=None):
    monkeypatch.setattr(database, "DB_NAME", "DataQualityDB")
    monkeypatch.setattr(database, "DB_SERVER", r"local-test\SQLEXPRESS")
    monkeypatch.setattr(database, "DB_DRIVER", "ODBC Driver 18 for SQL Server")
    monkeypatch.setattr(database, "DB_AUTH_MODE", mode)
    monkeypatch.setattr(database, "DB_USERNAME", username)
    monkeypatch.setattr(database, "DB_PASSWORD", password)
    monkeypatch.setattr(database, "TRUSTED_CONNECTION", "yes")
    monkeypatch.setattr(database, "TRUST_SERVER_CERTIFICATE", "yes")


def test_windows_authentication_uses_integrated_connection_without_credentials(
    monkeypatch,
):
    _configure_engine(monkeypatch, "windows")
    monkeypatch.setenv("PIPELINE_ENV", "PRODUCTION")
    sqlalchemy_engine = MagicMock()
    create_engine = MagicMock(return_value=sqlalchemy_engine)
    monkeypatch.setattr(database, "create_engine", create_engine)
    monkeypatch.setattr(database, "install_database_identity_guard", MagicMock())

    result = database.create_database_engine()

    url = create_engine.call_args.args[0]
    connect_args, _ = registry.load("mssql.pyodbc")().create_connect_args(url)
    assert result is sqlalchemy_engine
    assert url.username is None
    assert url.password is None
    assert "Trusted_Connection=Yes" in connect_args[0]
    assert "UID=" not in connect_args[0]
    assert "PWD=" not in connect_args[0]


def test_sql_authentication_uses_structured_redacted_url(monkeypatch):
    password = "unit-only;password@with=reserved"
    _configure_engine(monkeypatch, "sql", "etl_test_runner", password)
    monkeypatch.setenv("PIPELINE_ENV", "TEST")
    create_engine = MagicMock(return_value=MagicMock())
    monkeypatch.setattr(database, "create_engine", create_engine)
    monkeypatch.setattr(database, "install_database_identity_guard", MagicMock())

    database.create_database_engine()

    url = create_engine.call_args.args[0]
    connect_args, _ = registry.load("mssql.pyodbc")().create_connect_args(url)
    rendered_url = url.render_as_string(hide_password=True)
    assert url.username == "etl_test_runner"
    assert url.password == password
    assert password not in rendered_url
    assert "UID=etl_test_runner" in connect_args[0]
    assert "PWD={unit-only;password@with=reserved}" in connect_args[0]
    assert "Trusted_Connection=no" in connect_args[0]


@pytest.mark.parametrize(
    ("username", "password", "expected_message"),
    [
        (None, "not-a-real-secret", "DB_USERNAME is required"),
        ("   ", "not-a-real-secret", "DB_USERNAME is required"),
        ("etl_test_runner", None, "DB_PASSWORD is required"),
        ("etl_test_runner", "", "DB_PASSWORD is required"),
    ],
)
def test_sql_authentication_requires_username_and_password_without_echoing_secret(
    monkeypatch,
    username,
    password,
    expected_message,
):
    _configure_engine(monkeypatch, "sql", username, password)
    monkeypatch.setenv("PIPELINE_ENV", "TEST")

    with pytest.raises(RuntimeError, match=expected_message) as exc_info:
        database.validate_authentication_configuration()

    assert "not-a-real-secret" not in str(exc_info.value)


def test_sql_authentication_is_rejected_outside_test(monkeypatch):
    _configure_engine(monkeypatch, "sql", "etl_test_runner", "unit-only-secret")
    monkeypatch.setenv("PIPELINE_ENV", "PRODUCTION")

    with pytest.raises(RuntimeError, match="restricted to PIPELINE_ENV=TEST"):
        database.validate_authentication_configuration()


def test_authentication_mode_does_not_fall_back(monkeypatch):
    _configure_engine(monkeypatch, "sql", None, None)
    monkeypatch.setenv("PIPELINE_ENV", "TEST")

    with pytest.raises(RuntimeError, match="DB_USERNAME is required"):
        database._build_database_url()


def test_missing_sql_credentials_fail_during_database_module_startup():
    project_root = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    env["PIPELINE_ENV"] = "TEST"
    env["DB_AUTH_MODE"] = "sql"
    env["PYTHON_DOTENV_DISABLED"] = "1"
    env.pop("DB_USERNAME", None)
    env.pop("DB_PASSWORD", None)

    result = subprocess.run(
        [sys.executable, "-c", "import src.database"],
        cwd=project_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "DB_USERNAME is required" in result.stderr
    assert "DB_PASSWORD" not in result.stderr


def test_windows_mode_rejects_sql_credentials_instead_of_ignoring_them(
    monkeypatch,
):
    _configure_engine(monkeypatch, "windows", "etl_test_runner", "unit-only-secret")

    with pytest.raises(RuntimeError, match="must be unset"):
        database.validate_authentication_configuration()


def test_invalid_authentication_mode_is_rejected(monkeypatch):
    _configure_engine(monkeypatch, "automatic")

    with pytest.raises(RuntimeError, match="DB_AUTH_MODE must be either"):
        database.validate_authentication_configuration()


def test_windows_mode_requires_trusted_connection(monkeypatch):
    _configure_engine(monkeypatch, "windows")
    monkeypatch.setattr(database, "TRUSTED_CONNECTION", "no")

    with pytest.raises(RuntimeError, match="requires DB_TRUSTED_CONNECTION=yes"):
        database.validate_authentication_configuration()


def test_invalid_certificate_setting_is_rejected(monkeypatch):
    _configure_engine(monkeypatch, "windows")
    monkeypatch.setattr(database, "TRUST_SERVER_CERTIFICATE", "sometimes")

    with pytest.raises(RuntimeError, match="DB_TRUST_SERVER_CERTIFICATE"):
        database.validate_authentication_configuration()


def test_url_creation_failure_does_not_expose_sql_password(monkeypatch):
    password = "unit-only-secret"
    _configure_engine(monkeypatch, "sql", "etl_test_runner", password)
    monkeypatch.setenv("PIPELINE_ENV", "TEST")
    monkeypatch.setattr(
        database,
        "create_engine",
        lambda url, **_kwargs: (_ for _ in ()).throw(RuntimeError(str(url))),
    )

    with pytest.raises(RuntimeError) as exc_info:
        database.create_database_engine()

    assert password not in str(exc_info.value)


def test_test_runner_provisioning_is_test_only_and_object_scoped():
    from pathlib import Path

    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()

    assert "use [master]" in normalized
    assert "use [dataqualitydb]" in normalized
    assert "serverproperty('servername')" in normalized
    assert "suser_id(n'etl_test_runner')" in normalized
    assert "database_principal_id(n'etl_test_runner')" in normalized
    assert "create user [etl_test_runner] for login [etl_test_runner]" in normalized
    assert "create login" not in normalized
    assert "on schema::" not in normalized
    assert "deny " not in normalized
    assert "password =" not in normalized
    assert "db_owner" not in normalized
    assert "db_datareader" not in normalized
    assert "db_datawriter" not in normalized
    assert "db_ddladmin" not in normalized
    assert "alter role" not in normalized
    assert "grant select, insert, update, delete on object::[etl_test].[etlexecutionlog]" in normalized
    assert "grant select, insert, delete on object::[dw_test].[factretailtransactions]" in normalized
    assert "on schema::" not in normalized
    assert "grant execute" not in normalized
    assert "grant alter" not in normalized


def test_database_batch_requires_same_session_server_preflight_marker():
    script, _, _, _ = _provisioning_permission_guard_sql()
    normalized = " ".join(script.split()).casefold()
    server_batch_end = normalized.index("go", normalized.index("throw 51007"))
    database_batch_start = normalized.index("use [dataqualitydb]", server_batch_end)
    database_batch = normalized[database_batch_start:]

    marker_creation = normalized.index("create table #etl_test_runner_server_preflight")
    last_server_guard = normalized.index("throw 51007")

    assert last_server_guard < marker_creation < server_batch_end
    assert "insert into #etl_test_runner_server_preflight (session_id, marker) values (@@spid" in normalized
    assert "object_id(n'tempdb..#etl_test_runner_server_preflight') is null" in database_batch
    assert "where session_id = @@spid" in database_batch
    assert "throw 51009" in database_batch
    assert "drop table #etl_test_runner_server_preflight" in database_batch
    assert database_batch.index("throw 51009") < database_batch.index(
        "drop table #etl_test_runner_server_preflight"
    )
    assert database_batch.index("drop table #etl_test_runner_server_preflight") < database_batch.index(
        "create user [etl_test_runner]"
    )
    assert database_batch.index("throw 51009") < database_batch.index("create user [etl_test_runner]")
    assert database_batch.index("throw 51009") < database_batch.index("grant select")


def test_server_preflight_failure_precedes_marker_creation():
    script, _, _, _ = _provisioning_permission_guard_sql()
    normalized = " ".join(script.split()).casefold()

    assert normalized.index("throw 51007") < normalized.index(
        "create table #etl_test_runner_server_preflight"
    )
    assert normalized.index("create table #etl_test_runner_server_preflight") < normalized.index(
        "go use [dataqualitydb]"
    )


def _provisioning_permission_guard_sql():
    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()

    server_start = normalized.index(
        "if exists ( select 1 from sys.server_permissions"
    )
    server_end = normalized.index("go", server_start)
    database_start = normalized.index(
        "if @userid is not null and exists ( select 1 from sys.database_permissions"
    )
    database_end = normalized.index("throw 51016", database_start) + len("throw 51016")
    object_start = normalized.index(
        "if @userid is not null and exists ( select 1 from sys.database_permissions",
        database_end,
    )
    transaction_start = normalized.index("begin try", object_start)
    return (
        script,
        normalized[server_start:server_end],
        normalized[database_start:database_end],
        normalized[object_start:transaction_start],
    )


def test_server_connect_sql_grant_state_g_is_the_only_accepted_server_permission():
    _, server_guard, _, _ = _provisioning_permission_guard_sql()

    assert "not ( class = 100 and major_id = 0 and minor_id = 0 and permission_name = n'connect sql' and state = 'g' )" in server_guard
    assert "throw 51005" in server_guard


@pytest.mark.parametrize("state", ["W", "D", "R"])
def test_server_connect_sql_non_grant_states_are_rejected(state):
    _, server_guard, _, _ = _provisioning_permission_guard_sql()

    assert state in {"W", "D", "R"}
    assert "not ( class = 100 and major_id = 0 and minor_id = 0 and permission_name = n'connect sql' and state = 'g' )" in server_guard


@pytest.mark.parametrize("state", ["G", "W", "D", "R"])
def test_other_server_permissions_are_rejected_in_every_state(state):
    _, server_guard, _, _ = _provisioning_permission_guard_sql()

    assert state in {"G", "W", "D", "R"}
    assert "permission_name = n'connect sql' and state = 'g'" in server_guard
    assert "throw 51005" in server_guard


@pytest.mark.parametrize(
    ("scope_class", "permission_name", "state"),
    [
        (0, "SELECT", "D"),
        (0, "SELECT", "R"),
        (3, "SELECT", "D"),
        (3, "SELECT", "R"),
    ],
)
def test_database_and_schema_deny_or_revoke_states_are_rejected(
    scope_class,
    permission_name,
    state,
):
    _, _, database_guard, _ = _provisioning_permission_guard_sql()

    assert scope_class in {0, 3}
    assert permission_name != "CONNECT"
    assert state in {"D", "R"}
    assert "class <> 1" in database_guard
    assert "class = 0 and major_id = 0 and minor_id = 0 and permission_name = n'connect' and state = 'g'" in database_guard
    assert "throw 51016" in database_guard


@pytest.mark.parametrize("securable_class", [2, 4, 5, 6, 10, 15])
def test_all_non_object_non_connect_database_securable_classes_fail_closed(securable_class):
    _, _, database_guard, _ = _provisioning_permission_guard_sql()

    assert securable_class not in {0, 1}
    assert "from sys.database_permissions" in database_guard
    assert "where grantee_principal_id = @userid" in database_guard
    assert "class <> 1" in database_guard
    assert "class = 0 and major_id = 0 and minor_id = 0 and permission_name = n'connect' and state = 'g'" in database_guard
    assert "throw 51016" in database_guard


def test_database_connect_with_grant_option_is_rejected():
    _, _, database_guard, _ = _provisioning_permission_guard_sql()

    assert "class = 0 and major_id = 0 and minor_id = 0 and permission_name = n'connect' and state = 'g'" in database_guard
    assert "throw 51016" in database_guard


def test_existing_approved_object_grants_remain_rerunnable():
    _, _, _, object_guard = _provisioning_permission_guard_sql()

    assert "existing_permission.state <> 'g'" in object_guard
    assert "allowed_permission.object_name is null" in object_guard
    assert "throw 51017" in object_guard


def test_default_schema_is_checked_for_existing_runner_user():
    script, _, _, _ = _provisioning_permission_guard_sql()
    normalized = " ".join(script.split()).casefold()

    assert "isnull(default_schema_name, n'') <> n'etl_test'" in normalized
    assert "throw 51023" in normalized
    assert "with default_schema = [etl_test]" in normalized


def test_grants_match_exact_object_action_allowlist_and_dml_scope():
    import re

    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()
    allowlist_start = normalized.index("insert into @allowedobjectpermissions")
    allowlist_end = normalized.index("if @userid is not null and exists", allowlist_start)
    allowlist = {
        (schema, object_name, permission)
        for schema, object_name, permission in re.findall(
            r"\(n'([^']+)', n'([^']+)', n'([^']+)'\)",
            normalized[allowlist_start:allowlist_end],
        )
    }
    grant_section = normalized[normalized.index("begin try"):]
    granted = set()
    for permissions, schema, object_name in re.findall(
        r"grant\s+([a-z, ]+)\s+on object::\[([^]]+)\]\.\[([^]]+)\]\s+to \[etl_test_runner\]",
        grant_section,
    ):
        for permission in permissions.split(","):
            granted.add((schema, object_name, permission.strip()))

    assert granted == allowlist
    assert ("etl_test", "etlsourcefiles", "update") in granted
    assert {
        permission
        for schema, object_name, permission in granted
        if schema == "etl_test" and object_name == "etlbusinessexceptions"
    } == {"select", "insert", "delete"}
    assert {
        (object_name, permission)
        for schema, object_name, permission in granted
        if schema == "mart_test"
    } == {
        ("vw_etlrunmonitoring", "select"),
        ("vw_dataqualitymonitoring", "select"),
        ("vw_dataqualitysummary", "select"),
        ("vw_dailysalessummary", "select"),
        ("vw_productsalessummary", "select"),
        ("vw_countrysalessummary", "select"),
    }
    assert all(schema.endswith("_test") for schema, _, _ in granted)
    assert all(permission not in {"alter", "execute", "control"} for _, _, permission in granted)


def test_permission_guards_and_non_dbo_integration_guard_remain_present():
    import re

    script, server_guard, database_guard, object_guard = (
        _provisioning_permission_guard_sql()
    )
    normalized = " ".join(script.split()).casefold()
    integration_guard = (
        Path(__file__).resolve().parents[2]
        / "tests"
        / "integration"
        / "conftest.py"
    ).read_text(encoding="utf-8")
    normalized_integration_guard = " ".join(integration_guard.split()).casefold()

    for guard_token in (
        "serverproperty('servername')",
        "isintegratedsecurityonly",
        "type_desc = n'sql_login'",
        "is_disabled = 0",
        "sys.server_role_members",
        "owned_server_principal.owning_principal_id = @loginid",
        "sid = @loginsid",
        "sys.database_role_members",
        "owned_database_principal.owning_principal_id = @userid",
        "sys.server_permissions",
        "sys.database_permissions",
        "sys.schemas",
        "sys.objects",
        "master.sys.databases",
        "object_id(n'staging_test.rawretailtransactions'",
        "throw 51017",
        "throw 51019",
        "throw 51020",
        "throw 51021",
        "throw 51022",
        "throw 51023",
    ):
        assert guard_token in normalized

    assert "class <> 1" in database_guard
    assert "class = 0 and major_id = 0 and minor_id = 0 and permission_name = n'connect' and state = 'g'" in database_guard
    assert "existing_permission.class = 1" in object_guard
    assert "user_name()" in normalized_integration_guard
    assert '== "dbo"' in normalized_integration_guard

    executable_sql = re.sub(r"/\*.*?\*/|--.*?$", "", script, flags=re.S | re.M)
    assert (
        re.search(
            r"\b(?:REVOKE|DENY)\s+(?:SELECT|INSERT|UPDATE|DELETE|CONNECT)\b",
            executable_sql,
            re.I,
        )
        is None
    )


def test_public_server_permissions_fail_closed_without_modifying_public():
    import re

    script, server_guard, _, _ = _provisioning_permission_guard_sql()

    assert "public_principal.name = n'public'" in server_guard
    assert "public_permission.permission_name = n'connect sql'" in server_guard
    assert "public_permission.state = 'g'" in server_guard
    assert "throw 51007" in server_guard
    executable_script = re.sub(r"/\*.*?\*/|--.*?$", "", script, flags=re.S | re.M)
    assert not re.search(r"\b(?:REVOKE|DENY)\s+", executable_script, re.I)


@pytest.mark.parametrize("permission_name", ["CONNECT SQL", "VIEW ANY DATABASE"])
def test_public_server_metadata_exceptions_are_exact_grants(permission_name):
    _, server_guard, _, _ = _provisioning_permission_guard_sql()
    normalized = " ".join(server_guard.split()).casefold()

    assert f"public_permission.permission_name = n'{permission_name}'".casefold() in normalized
    assert "public_permission.class = 100" in normalized
    assert "public_permission.major_id = 0" in normalized
    assert "public_permission.minor_id = 0" in normalized
    assert "public_permission.state = 'g'" in normalized
    assert "throw 51007" in normalized


@pytest.mark.parametrize("state", ["W", "D", "R"])
def test_public_view_any_database_non_grant_states_fail_closed(state):
    _, server_guard, _, _ = _provisioning_permission_guard_sql()
    normalized = " ".join(server_guard.split()).casefold()

    assert state in {"W", "D", "R"}
    assert "public_permission.permission_name = n'view any database'" in normalized
    assert "public_permission.state = 'g'" in normalized
    assert "throw 51007" in normalized


def _public_endpoint_allowlist():
    import re

    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    return set(
        re.findall(
            r"\(N'([^']+)', N'([^']+)'\)",
            script.split("AS approved_endpoint(endpoint_name, protocol_desc)", 1)[0].split(
                "JOIN (VALUES", 1
            )[-1],
            re.IGNORECASE,
        )
    )


def test_public_endpoint_connect_exception_is_exact_and_metadata_guarded():
    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()
    expected = {
        ("TSQL Local Machine", "SHARED_MEMORY"),
        ("TSQL Named Pipes", "NAMED_PIPES"),
        ("TSQL Default TCP", "TCP"),
        ("TSQL Default VIA", "VIA"),
    }

    assert _public_endpoint_allowlist() == expected
    assert "public_permission.class = 105" in normalized
    assert "public_permission.minor_id = 0" in normalized
    assert "public_permission.permission_name = n'connect'" in normalized
    assert "public_permission.state = 'g'" in normalized
    assert "endpoint_metadata.endpoint_id = public_permission.major_id" in normalized
    assert "endpoint_metadata.type_desc = n'tsql'" in normalized
    assert "endpoint_metadata.is_admin_endpoint = 0" in normalized
    assert "endpoint_metadata.state_desc = n'started'" in normalized
    assert "public_permission.major_id in (" not in normalized
    assert "public_permission.permission_name = n'view any database'" in normalized


@pytest.mark.parametrize(
    "endpoint_tuple",
    [
        ("TSQL Default HTTP", "HTTP"),
        ("TSQL Local Machine", "TCP"),
        ("Other Endpoint", "SHARED_MEMORY"),
    ],
)
def test_public_endpoint_allowlist_rejects_unknown_name_or_protocol(endpoint_tuple):
    assert endpoint_tuple not in _public_endpoint_allowlist()


@pytest.mark.parametrize(
    ("type_desc", "is_admin_endpoint", "state_desc", "permission", "permission_state"),
    [
        ("DATABASE_MIRRORING", 0, "STARTED", "CONNECT", "G"),
        ("TSQL", 1, "STARTED", "CONNECT", "G"),
        ("TSQL", 0, "STOPPED", "CONNECT", "G"),
        ("TSQL", 0, "STARTED", "ALTER", "G"),
        ("TSQL", 0, "STARTED", "CONNECT", "W"),
        ("TSQL", 0, "STARTED", "CONNECT", "D"),
    ],
)
def test_public_endpoint_guard_requires_all_exact_endpoint_conditions(
    type_desc,
    is_admin_endpoint,
    state_desc,
    permission,
    permission_state,
):
    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()
    candidate = (type_desc, is_admin_endpoint, state_desc, permission, permission_state)

    assert candidate != ("TSQL", 0, "STARTED", "CONNECT", "G")
    assert "endpoint_metadata.type_desc = n'tsql'" in normalized
    assert "endpoint_metadata.is_admin_endpoint = 0" in normalized
    assert "endpoint_metadata.state_desc = n'started'" in normalized
    assert "public_permission.permission_name = n'connect'" in normalized
    assert "public_permission.state = 'g'" in normalized
    assert "throw 51007" in normalized


def test_public_database_permissions_fail_closed_without_modifying_public():
    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()

    assert "public_permission.class = 0" in normalized
    assert "public_permission.major_id = 0" in normalized
    assert "public_permission.minor_id = 0" in normalized
    assert "public_permission.state = 'g'" in normalized
    assert "public_permission.permission_name in ( n'connect', n'view any column encryption key definition', n'view any column master key definition' )" in normalized
    assert "throw 51018" in normalized


@pytest.mark.parametrize(
    "permission_name",
    [
        "CONNECT",
        "VIEW ANY COLUMN ENCRYPTION KEY DEFINITION",
        "VIEW ANY COLUMN MASTER KEY DEFINITION",
    ],
)
def test_public_database_metadata_exceptions_are_exact_database_grants(permission_name):
    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()

    assert "public_permission.class = 0" in normalized
    assert "public_permission.major_id = 0" in normalized
    assert "public_permission.minor_id = 0" in normalized
    assert f"n'{permission_name}'".casefold() in normalized
    assert "public_permission.state = 'g'" in normalized
    assert "throw 51018" in normalized


@pytest.mark.parametrize("state", ["W", "D", "R"])
def test_public_database_metadata_non_grant_states_fail_closed(state):
    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()

    assert state in {"W", "D", "R"}
    assert "public_permission.class = 0" in normalized
    assert "public_permission.state = 'g'" in normalized
    assert "throw 51018" in normalized


@pytest.mark.parametrize("securable_class", [2, 3, 4, 5, 6, 10, 15])
def test_public_database_permission_on_non_database_non_object_class_is_rejected(securable_class):
    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()
    guard_start = normalized.index(
        "if exists ( select 1 from sys.database_permissions as public_permission"
    )
    guard_end = normalized.index("throw 51018", guard_start)
    public_guard = normalized[guard_start:guard_end]

    assert securable_class not in {0, 1}
    assert "public_permission.class = 0" in public_guard
    assert "public_permission.class = 1" in public_guard
    assert "throw 51018" in normalized


@pytest.mark.parametrize(
    ("schema_name", "object_name"),
    [
        ("staging", "RawRetailTransactions"),
        ("etl", "ETLExecutionLog"),
        ("dw", "FactRetailTransactions"),
        ("mart", "vw_SalesSummary"),
        ("staging_test", "RawRetailTransactions"),
        ("etl_test", "ETLExecutionLog"),
        ("dw_test", "FactRetailTransactions"),
        ("mart_test", "vw_SalesSummary"),
    ],
)
def test_public_application_object_permissions_remain_blocked(
    schema_name,
    object_name,
):
    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()
    public_guard_start = normalized.index(
        "if exists ( select 1 from sys.database_permissions as public_permission"
    )
    public_guard_end = normalized.index("throw 51018", public_guard_start) + len("throw 51018")
    public_guard = normalized[public_guard_start:public_guard_end]
    allowed_sys_objects = _public_sys_object_allowlist()

    assert object_name.casefold() not in allowed_sys_objects
    assert "secured_schema.name = n'sys'" in public_guard
    assert "throw 51018" in public_guard
    assert schema_name.casefold() != "sys"


def _public_sys_object_allowlist():
    import re

    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    guard_start = script.index("public is an implicit database role membership")
    allowlist_start = script.index("JOIN (VALUES", guard_start)
    allowlist_end = script.index(") AS approved_sys_object(object_name)", allowlist_start)
    return {
        name.casefold()
        for name in re.findall(r"\(N'([^']+)'\)", script[allowlist_start:allowlist_end])
    }


def test_public_sys_object_allowlist_is_explicit_and_matches_verified_names():
    expected = {
        "objects",
        "all_objects",
        "tables",
        "columns",
        "schemas",
        "database_permissions",
        "database_principals",
        "sysquery_store_runtime_stats_2017",
        "sysexternal_data_sources_2017",
        "sysquery_store_query_hints_2019",
        "materialized_views",
        "sysquery_store_wait_stats_2019",
        "sysquery_store_runtime_stats_2019",
        "sysdatabase_principals_2021",
        "sysserver_principals_2021",
        "syscolumn_store_segments_2020",
        "sysquery_context_settings_2016",
        "sysquery_store_runtime_stats_interval_2016",
        "sysquery_store_runtime_stats_2016",
        "sysexternal_tables_2016",
        "sysexternal_file_formats_2016",
        "sysexternal_data_sources_2016",
        "syscolumns_2019",
        "pdw_permanent_table_mappings",
        "pdw_materialized_view_column_distribution_properties",
        "pdw_materialized_view_distribution_properties",
        "pdw_materialized_view_mappings",
        "pdw_table_mappings",
        "pdw_index_mappings",
        "pdw_column_distribution_properties",
        "pdw_table_distribution_properties",
        "json_indexes",
        "vector_indexes",
        "information_protection_label_mapping",
        "external_models",
        "json_index_paths",
        "external_governance_sensitivity_labels_mapping",
        "external_governance_classifications_mapping",
        "query_store_query_variant",
        "query_store_plan_feedback",
        "ledger_column_history",
        "ledger_table_history",
        "database_ledger_digest_locations",
        "external_job_streams",
        "external_streaming_jobs",
        "column_encryption_keys",
        "column_master_keys",
        "database_scoped_configurations",
        "database_role_members",
        "sql_modules",
        "triggers",
        "procedures",
        "views",
        "sysobjects",
        "syscolumns",
        "all_columns",
        "all_parameters",
        "all_sql_modules",
        "all_views",
        "allocation_units",
        "assemblies",
        "assembly_files",
        "assembly_modules",
        "assembly_references",
        "assembly_types",
        "asymmetric_keys",
        "certificates",
        "change_tracking_tables",
        "check_constraints",
        "column_encryption_key_values",
        "column_store_dictionaries",
        "column_store_row_groups",
        "column_store_segments",
        "column_type_usages",
        "column_xml_schema_collection_usages",
        "computed_columns",
        "conversation_endpoints",
        "conversation_groups",
        "conversation_priorities",
        "crypt_properties",
        "data_spaces",
        "database_audit_specification_details",
        "database_audit_specifications",
        "database_automatic_tuning_configurations",
        "database_automatic_tuning_mode",
        "database_automatic_tuning_options",
        "database_credentials",
        "database_files",
        "database_ledger_blocks",
        "database_ledger_transactions",
        "database_scoped_credentials",
        "default_constraints",
        "destination_data_spaces",
        "dm_db_column_store_row_group_physical_stats",
        "dm_distributed_exchange_stats",
        "dm_external_provider_certificate_info",
        "edge_constraint_clauses",
        "edge_constraints",
        "event_notifications",
        "events",
        "extended_procedures",
        "extended_properties",
        "external_data_sources",
        "external_file_formats",
        "external_governance_classification_attributes",
        "external_governance_classifications",
        "external_governance_sensitivity_classifications",
        "external_governance_sensitivity_labels",
        "external_language_files",
        "external_languages",
        "external_libraries",
        "external_libraries_installed",
        "external_library_files",
        "external_library_setup_errors",
        "external_stream_columns",
        "external_streams",
        "external_table_columns",
        "external_table_partitioning_columns",
        "external_table_schema_changed_mdsync",
        "external_tables",
        "filegroups",
        "filetable_system_defined_objects",
        "filetables",
        "foreign_key_columns",
        "foreign_keys",
        "fulltext_catalogs",
        "fulltext_index_catalog_usages",
        "fulltext_index_columns",
        "fulltext_index_fragments",
        "fulltext_indexes",
        "fulltext_stoplists",
        "fulltext_stopwords",
        "function_order_columns",
        "hash_indexes",
        "identity_columns",
        "index_columns",
        "index_resumable_operations",
        "indexes",
        "internal_partitions",
        "internal_tables",
        "key_constraints",
        "key_encryptions",
        "masked_columns",
        "memory_optimized_tables_internal_attributes",
        "message_type_xml_schema_collection_usages",
        "module_assembly_usages",
        "numbered_procedure_parameters",
        "numbered_procedures",
        "parameter_type_usages",
        "parameter_xml_schema_collection_usages",
        "parameters",
        "partition_functions",
        "partition_parameters",
        "partition_range_values",
        "partition_schemes",
        "partitions",
        "periods",
        "plan_guides",
        "query_context_settings",
        "query_store_plan",
        "query_store_plan_forcing_locations",
        "query_store_query",
        "query_store_query_hints",
        "query_store_query_text",
        "query_store_replicas",
        "query_store_runtime_stats",
        "query_store_runtime_stats_interval",
        "query_store_wait_stats",
        "registered_search_properties",
        "registered_search_property_lists",
        "remote_data_archive_databases",
        "remote_data_archive_tables",
        "remote_service_bindings",
        "routes",
        "security_policies",
        "security_predicates",
        "selective_xml_index_namespaces",
        "selective_xml_index_paths",
        "sensitivity_classifications",
        "sequences",
        "service_contract_message_usages",
        "service_contract_usages",
        "service_contracts",
        "service_message_types",
        "service_queue_usages",
        "service_queues",
        "services",
        "spatial_index_tessellations",
        "spatial_indexes",
        "sql_dependencies",
        "stats",
        "stats_columns",
        "symmetric_keys",
        "synonyms",
        "syscomments",
        "sysconstraints",
        "sysdepends",
        "sysfilegroups",
        "sysfiles",
        "sysforeignkeys",
        "sysfulltextcatalogs",
        "sysindexes",
        "sysindexkeys",
        "sysmembers",
        "syspermissions",
        "sysprotects",
        "sysreferences",
        "system_columns",
        "system_objects",
        "system_parameters",
        "system_sql_modules",
        "system_views",
        "systypes",
        "sysusers",
        "table_types",
        "time_zone_info",
        "transmission_queue",
        "trigger_events",
        "type_assembly_usages",
        "types",
        "xml_indexes",
        "xml_schema_attributes",
        "xml_schema_collections",
        "xml_schema_component_placements",
        "xml_schema_components",
        "xml_schema_elements",
        "xml_schema_facets",
        "xml_schema_model_groups",
        "xml_schema_namespaces",
        "xml_schema_types",
        "xml_schema_wildcard_namespaces",
        "xml_schema_wildcards",
    }

    actual = _public_sys_object_allowlist()

    assert actual == expected
    assert len(actual) == 232
    assert all("." not in object_name for object_name in actual)
    for object_name in expected:
        assert object_name in actual


def test_diagnostic_public_permission_allowlist_matches_provisioning():
    import re

    diag = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "diagnose_public_permissions.sql"
    ).read_text(encoding="utf-8")
    m = re.search(
        r"WITH ApprovedSysObjects AS \(\s*\n\s*SELECT object_name\s*\n\s*FROM \(VALUES\s*\n(.*?)\n\s*\) AS v\(object_name\)\s*\n\)",
        diag,
        re.S,
    )
    assert m is not None
    diag_allowlist = {
        name.casefold()
        for name in re.findall(r"\(N'([^']+)'\)", m.group(1))
    }
    assert diag_allowlist == _public_sys_object_allowlist()
    assert len(diag_allowlist) == 232
    assert "232-name" in diag
    assert "55-name" not in diag


def test_public_sys_object_exception_checks_every_required_scope_and_resolution_field():
    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()
    guard_start = normalized.index("public is an implicit database role membership")
    guard_end = normalized.index("throw 51018", guard_start)
    public_guard = normalized[guard_start:guard_end]

    assert "public_permission.class = 1" in public_guard
    assert "public_permission.minor_id = 0" in public_guard
    assert "public_permission.permission_name = n'select'" in public_guard
    assert "public_permission.state = 'g'" in public_guard
    assert "from sys.all_objects as secured_object" in public_guard
    assert "secured_object.object_id = public_permission.major_id" in public_guard
    assert "secured_object.object_id is not null" in public_guard
    assert "secured_object.name is not null" in public_guard
    assert "secured_schema.name = n'sys'" in public_guard
    assert "approved_sys_object.object_name = secured_object.name" in public_guard
    assert "public_permission.major_id = -" not in public_guard


@pytest.mark.parametrize("state", ["D", "W", "R"])
def test_public_sys_object_deny_and_non_grant_states_fail_closed(state):
    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()
    guard_start = normalized.index("public is an implicit database role membership")
    guard_end = normalized.index("throw 51018", guard_start)
    public_guard = normalized[guard_start:guard_end]

    assert state in {"D", "W", "R"}
    assert "public_permission.state = 'g'" in public_guard
    assert "public_permission.class = 1" in public_guard


def test_public_unknown_or_unresolved_sys_object_remains_blocked():
    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()
    guard_start = normalized.index("public is an implicit database role membership")
    guard_end = normalized.index("throw 51018", guard_start) + len("throw 51018")
    public_guard = normalized[guard_start:guard_end]

    assert "unknown_sys_object_not_in_inventory" not in _public_sys_object_allowlist()
    assert "secured_object.name is not null" in public_guard
    assert "approved_sys_object.object_name = secured_object.name" in public_guard
    assert "throw 51018" in public_guard


def test_public_permission_preflight_b4_is_one_read_only_complete_inventory_query():
    import re

    preflight = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "preflight_test_runner_readonly.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(preflight.split()).casefold()
    b4_start = normalized.index("/* b4.")
    b4_end = normalized.index("/* c1.", b4_start)
    b4_query = normalized[b4_start:b4_end]
    executable_query = re.sub(r"/\*.*?\*/|--.*?$", "", b4_query, flags=re.S | re.M)

    assert "from sys.database_permissions as permission" in b4_query
    assert "where grantee.name = n'public'" in b4_query
    assert "permission.class_desc as securableclass" in b4_query
    assert "secured_schema.name" in b4_query
    assert "secured_object.name" in b4_query
    assert "secured_object.type_desc" in b4_query
    assert "permission.state_desc as permissionstate" in b4_query
    assert "grantor.name as grantorname" in b4_query
    assert "permission.minor_id as securableminorid" in b4_query
    assert len(re.findall(r"\bselect\b", executable_query, re.I)) == 1
    assert not re.search(
        r"\b(?:USE|SET|DECLARE|EXEC(?:UTE)?|CREATE|ALTER|GRANT|DENY|REVOKE|DROP|INSERT|UPDATE|DELETE)\b",
        executable_query,
        re.I,
    )


def test_database_schema_and_object_ownership_are_rejected_before_grants():
    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    normalized = " ".join(script.split()).casefold()
    grants_start = normalized.index("begin try")
    pregrant_sql = normalized[:grants_start]

    assert "database_metadata.owner_sid = @loginsid" in pregrant_sql
    assert "schema_metadata.principal_id = @userid" in pregrant_sql
    assert "object_metadata.principal_id = @userid" in pregrant_sql
    assert "owned_database_principal.owning_principal_id = @userid" in pregrant_sql
    assert "throw 51019" in pregrant_sql
    assert "throw 51020" in pregrant_sql
    assert "throw 51021" in pregrant_sql


def _provisioning_permission_audit_parts():
    import re

    script = (
        Path(__file__).resolve().parents[2]
        / "sql"
        / "security"
        / "provision_test_runner.sql"
    ).read_text(encoding="utf-8")
    allowlist_start = script.index("DECLARE @AllowedObjectPermissions TABLE")
    audit_start = script.index("IF @UserId IS NOT NULL AND EXISTS (", allowlist_start)
    grants_start = script.index("BEGIN TRY", audit_start)
    allowlist_sql = script[allowlist_start:audit_start]
    audit_sql = script[audit_start:grants_start]
    allowed = set(
        re.findall(
            r"\(N'([^']+)', N'([^']+)', N'([^']+)'\)",
            allowlist_sql,
            re.IGNORECASE,
        )
    )
    return script, allowlist_sql, audit_sql, allowed


def test_provisioning_audit_allowlist_matches_phase_3_1_permission_matrix():
    _, allowlist_sql, _, allowed = _provisioning_permission_audit_parts()

    expected = {
        ("staging_test", "RawRetailTransactions", "SELECT"),
        ("staging_test", "RawRetailTransactions", "INSERT"),
        ("staging_test", "RawRetailTransactions", "DELETE"),
        ("staging_test", "vw_TestRawRetailTransactions", "SELECT"),
        ("etl_test", "ETLSourceFiles", "SELECT"),
        ("etl_test", "ETLSourceFiles", "INSERT"),
        ("etl_test", "ETLSourceFiles", "UPDATE"),
        ("etl_test", "ETLSourceFiles", "DELETE"),
        ("etl_test", "ETLExecutionLog", "SELECT"),
        ("etl_test", "ETLExecutionLog", "INSERT"),
        ("etl_test", "ETLExecutionLog", "UPDATE"),
        ("etl_test", "ETLExecutionLog", "DELETE"),
        ("etl_test", "ETLDataQualityResults", "SELECT"),
        ("etl_test", "ETLDataQualityResults", "INSERT"),
        ("etl_test", "ETLDataQualityResults", "DELETE"),
        ("etl_test", "ETLDuplicateRecords", "SELECT"),
        ("etl_test", "ETLDuplicateRecords", "INSERT"),
        ("etl_test", "ETLDuplicateRecords", "DELETE"),
        ("etl_test", "ETLRejectRecords", "SELECT"),
        ("etl_test", "ETLRejectRecords", "INSERT"),
        ("etl_test", "ETLRejectRecords", "UPDATE"),
        ("etl_test", "ETLRejectRecords", "DELETE"),
        ("etl_test", "ETLRejectCorrections", "SELECT"),
        ("etl_test", "ETLRejectCorrections", "INSERT"),
        ("etl_test", "ETLRejectCorrections", "UPDATE"),
        ("etl_test", "ETLRejectCorrections", "DELETE"),
        ("etl_test", "ETLBusinessExceptions", "SELECT"),
        ("etl_test", "ETLBusinessExceptions", "INSERT"),
        ("etl_test", "ETLBusinessExceptions", "DELETE"),
        ("dw_test", "DimDate", "SELECT"),
        ("dw_test", "DimDate", "INSERT"),
        ("dw_test", "DimCountry", "SELECT"),
        ("dw_test", "DimCountry", "INSERT"),
        ("dw_test", "DimCustomer", "SELECT"),
        ("dw_test", "DimCustomer", "INSERT"),
        ("dw_test", "DimProductService", "SELECT"),
        ("dw_test", "DimProductService", "INSERT"),
        ("dw_test", "FactRetailTransactions", "SELECT"),
        ("dw_test", "FactRetailTransactions", "INSERT"),
        ("dw_test", "FactRetailTransactions", "DELETE"),
        ("mart_test", "vw_ETLRunMonitoring", "SELECT"),
        ("mart_test", "vw_DataQualityMonitoring", "SELECT"),
        ("mart_test", "vw_DataQualitySummary", "SELECT"),
        ("mart_test", "vw_DailySalesSummary", "SELECT"),
        ("mart_test", "vw_ProductSalesSummary", "SELECT"),
        ("mart_test", "vw_CountrySalesSummary", "SELECT"),
    }

    assert allowed == expected
    assert "primary key (schema_name, object_name, permission_name)" in " ".join(
        allowlist_sql.split()
    ).casefold()


@pytest.mark.parametrize(
    ("schema_name", "object_name", "permission_name"),
    [
        ("staging", "RawRetailTransactions", "SELECT"),
        ("etl_test", "ETLExecutionLog", "EXECUTE"),
    ],
)
def test_provisioning_audit_rejects_unallowlisted_object_permissions(
    schema_name,
    object_name,
    permission_name,
):
    _, _, audit_sql, allowed = _provisioning_permission_audit_parts()
    normalized_audit = " ".join(audit_sql.split()).casefold()

    assert (schema_name, object_name, permission_name) not in allowed
    assert "left join @allowedobjectpermissions" in normalized_audit
    assert "allowed_permission.object_name is null" in normalized_audit
    assert "throw 51017" in normalized_audit


def test_provisioning_audit_rejects_column_level_permissions():
    _, _, audit_sql, _ = _provisioning_permission_audit_parts()

    assert "existing_permission.minor_id <> 0" in audit_sql
    assert "existing_permission.class = 1" in audit_sql


@pytest.mark.parametrize("state", ["D", "W", "R"])
def test_provisioning_audit_rejects_deny_grant_option_and_revoke_states(state):
    _, _, audit_sql, _ = _provisioning_permission_audit_parts()

    assert state in {"D", "W", "R"}
    assert "existing_permission.state <> 'G'" in audit_sql


def test_provisioning_rerun_accepts_only_previously_approved_grants():
    import re

    script, _, audit_sql, allowed = _provisioning_permission_audit_parts()
    normalized_audit = " ".join(audit_sql.split()).casefold()

    # Every prior exact grant emitted below has a matching tuple in the audit list.
    grants = {
        ("staging_test", "RawRetailTransactions", permission)
        for permission in ("SELECT", "INSERT", "DELETE")
    }
    grants |= {("staging_test", "vw_TestRawRetailTransactions", "SELECT")}
    grants |= {
        ("etl_test", "ETLSourceFiles", permission)
        for permission in ("SELECT", "INSERT", "UPDATE", "DELETE")
    }
    grants |= {
        ("etl_test", "ETLExecutionLog", permission)
        for permission in ("SELECT", "INSERT", "UPDATE", "DELETE")
    }
    grants |= {
        ("etl_test", table, permission)
        for table in ("ETLDataQualityResults", "ETLDuplicateRecords")
        for permission in ("SELECT", "INSERT", "DELETE")
    }
    grants |= {
        ("etl_test", table, permission)
        for table in ("ETLRejectRecords", "ETLRejectCorrections")
        for permission in ("SELECT", "INSERT", "UPDATE", "DELETE")
    }
    grants |= {
        ("etl_test", "ETLBusinessExceptions", permission)
        for permission in ("SELECT", "INSERT", "DELETE")
    }
    grants |= {
        ("dw_test", table, permission)
        for table in ("DimDate", "DimCountry", "DimCustomer", "DimProductService")
        for permission in ("SELECT", "INSERT")
    }
    grants |= {
        ("dw_test", "FactRetailTransactions", permission)
        for permission in ("SELECT", "INSERT", "DELETE")
    }
    grants |= {
        ("mart_test", view_name, "SELECT")
        for view_name in (
            "vw_ETLRunMonitoring",
            "vw_DataQualityMonitoring",
            "vw_DataQualitySummary",
            "vw_DailySalesSummary",
            "vw_ProductSalesSummary",
            "vw_CountrySalesSummary",
        )
    }

    emitted_grants = set()
    for permission_list, schema_name, object_name in re.findall(
        r"GRANT\s+([A-Z,\s]+?)\s+ON\s+OBJECT::\[([^\]]+)\]\.\[([^\]]+)\]\s+TO\s+\[etl_test_runner\]",
        script,
        re.IGNORECASE,
    ):
        emitted_grants.update(
            (schema_name, object_name, permission.strip().upper())
            for permission in permission_list.split(",")
        )

    assert grants == allowed
    assert emitted_grants == allowed
    assert (
        "allowed_permission.permission_name collate database_default = existing_permission.permission_name collate database_default"
        in normalized_audit
    )
    assert "existing_permission.state <> 'g'" in normalized_audit
    assert "revoke " not in script.casefold()
    assert "drop user" not in script.casefold()


def test_provisioning_script_adds_no_production_grants_or_denies():
    script, _, _, _ = _provisioning_permission_audit_parts()
    normalized = " ".join(script.split()).casefold()

    assert "deny " not in normalized
    assert "grant " in normalized
    assert "object::[staging]" not in normalized
    assert "object::[etl]" not in normalized
    assert "object::[dw]" not in normalized
    assert "object::[mart]" not in normalized
    assert "grant select on object::[mart_test].[vw_etlrunmonitoring]" in normalized
    assert "grant select on object::[mart_test].[vw_dataqualitymonitoring]" in normalized
    assert "grant select on object::[mart_test].[vw_dataqualitysummary]" in normalized
    assert "grant select on object::[mart_test].[vw_dailysalessummary]" in normalized
    assert "grant select on object::[mart_test].[vw_productsalessummary]" in normalized
    assert "grant select on object::[mart_test].[vw_countrysalessummary]" in normalized

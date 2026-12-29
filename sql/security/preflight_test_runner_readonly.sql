/*
    READ-ONLY DBA preflight for etl_test_runner.
    Every executable statement in this file is a SELECT query.

    In SSMS, run Sections A1-A4 in master and Sections B1-D4 in
    DataQualityDB. This file intentionally contains no USE, SET, DECLARE,
    EXEC/EXECUTE, DDL, DML, GRANT, DENY, or REVOKE statement. Run as an
    independently authorized DBA for catalog visibility. After etl_test_runner
    has been created and granted the reviewed permissions, run Sections D1-D3
    again in a direct session authenticated as etl_test_runner to inspect that
    session's effective permissions.
*/

/* A1. Current server/database identity and SQL authentication mode (master). */
SELECT
    CONVERT(sysname, SERVERPROPERTY('ServerName')) AS ServerName,
    DB_NAME() AS CurrentDatabase,
    DB_ID() AS CurrentDatabaseID,
    ORIGINAL_LOGIN() AS OriginalLogin,
    SUSER_SNAME() AS CurrentServerPrincipal,
    USER_NAME() AS CurrentDatabaseUser,
    APP_NAME() AS ApplicationName,
    CONVERT(int, SERVERPROPERTY('IsIntegratedSecurityOnly')) AS IsIntegratedSecurityOnly;

/* A2. Existence and properties of the proposed server login. */
SELECT
    CAST(CASE WHEN p.principal_id IS NULL THEN 0 ELSE 1 END AS bit) AS LoginExists,
    N'etl_test_runner' AS RequestedLoginName,
    p.name AS LoginName,
    p.type AS LoginTypeCode,
    p.type_desc AS LoginType,
    p.is_disabled AS IsDisabled,
    p.sid AS LoginSid,
    p.default_database_name AS DefaultDatabase,
    p.create_date AS CreateDate,
    p.modify_date AS ModifyDate
FROM (SELECT 1 AS AnchorValue) AS anchor_row
LEFT JOIN sys.server_principals AS p
  ON p.name = N'etl_test_runner';

/* A3. Direct server-role membership for the proposed login. */
SELECT
    member_principal.name AS LoginName,
    role_principal.name AS ServerRoleName,
    role_principal.type_desc AS ServerRoleType
FROM sys.server_role_members AS role_membership
JOIN sys.server_principals AS member_principal
  ON member_principal.principal_id = role_membership.member_principal_id
JOIN sys.server_principals AS role_principal
  ON role_principal.principal_id = role_membership.role_principal_id
WHERE member_principal.name = N'etl_test_runner'
ORDER BY role_principal.name;

/* A4. Direct server permission rows for the login and visible public principal. */
SELECT
    grantee.name AS GranteeName,
    grantee.type_desc AS GranteeType,
    permission.class_desc AS SecurableClass,
    permission.major_id AS SecurableMajorID,
    permission.minor_id AS SecurableMinorID,
    permission.permission_name AS PermissionName,
    permission.state AS PermissionStateCode,
    permission.state_desc AS PermissionState,
    grantor.name AS GrantorName
FROM sys.server_permissions AS permission
LEFT JOIN sys.server_principals AS grantee
  ON grantee.principal_id = permission.grantee_principal_id
LEFT JOIN sys.server_principals AS grantor
  ON grantor.principal_id = permission.grantor_principal_id
WHERE grantee.name IN (N'etl_test_runner', N'public')
ORDER BY grantee.name, permission.class, permission.major_id,
         permission.minor_id, permission.permission_name;

/* B1. Database context and login-to-user SID mapping (DataQualityDB). */
SELECT
    DB_NAME() AS CurrentDatabase,
    DB_ID() AS CurrentDatabaseID,
    N'etl_test_runner' AS RequestedPrincipalName,
    server_principal.name AS LoginName,
    server_principal.type_desc AS LoginType,
    server_principal.is_disabled AS LoginIsDisabled,
    server_principal.sid AS LoginSid,
    database_principal.name AS DatabaseUserName,
    database_principal.type_desc AS DatabaseUserType,
    database_principal.sid AS DatabaseUserSid,
    database_principal.default_schema_name AS DefaultSchema,
    CASE
        WHEN server_principal.sid IS NULL OR database_principal.sid IS NULL THEN NULL
        WHEN server_principal.sid = database_principal.sid THEN 1
        ELSE 0
    END AS SidMatches
FROM (SELECT 1 AS AnchorValue) AS anchor_row
LEFT JOIN master.sys.server_principals AS server_principal
  ON server_principal.name = N'etl_test_runner'
LEFT JOIN sys.database_principals AS database_principal
  ON database_principal.name = N'etl_test_runner';

/* B2. Database-role membership for the mapped user. */
SELECT
    member_principal.name AS DatabaseUserName,
    role_principal.name AS DatabaseRoleName,
    role_principal.type_desc AS DatabaseRoleType
FROM sys.database_role_members AS role_membership
JOIN sys.database_principals AS member_principal
  ON member_principal.principal_id = role_membership.member_principal_id
JOIN sys.database_principals AS role_principal
  ON role_principal.principal_id = role_membership.role_principal_id
WHERE member_principal.name = N'etl_test_runner'
ORDER BY role_principal.name;

/* B3. All direct database/schema/object permission rows for target user and public. */
SELECT
    grantee.name AS GranteeName,
    grantee.type_desc AS GranteeType,
    permission.class AS SecurableClassCode,
    permission.class_desc AS SecurableClass,
    CASE
        WHEN permission.class = 0 THEN DB_NAME()
        WHEN permission.class = 1 THEN
            CONCAT(QUOTENAME(OBJECT_SCHEMA_NAME(permission.major_id)), N'.',
                   QUOTENAME(OBJECT_NAME(permission.major_id)))
        WHEN permission.class = 3 THEN QUOTENAME(SCHEMA_NAME(permission.major_id))
        ELSE CONCAT(N'class=', permission.class, N'; major_id=', permission.major_id)
    END AS SecurableName,
    permission.major_id AS SecurableMajorID,
    permission.minor_id AS SecurableMinorID,
    permission.permission_name AS PermissionName,
    permission.state AS PermissionStateCode,
    permission.state_desc AS PermissionState,
    grantor.name AS GrantorName
FROM sys.database_permissions AS permission
JOIN sys.database_principals AS grantee
  ON grantee.principal_id = permission.grantee_principal_id
LEFT JOIN sys.database_principals AS grantor
  ON grantor.principal_id = permission.grantor_principal_id
WHERE grantee.name IN (N'etl_test_runner', N'public')
ORDER BY grantee.name, permission.class, permission.major_id,
         permission.minor_id, permission.permission_name;

/* B4. Complete direct permission inventory for public, with object/schema metadata.
   Run this single SELECT to review every visible database permission row assigned
   to public. NULL metadata or an unrecognized class requires DBA review. */
SELECT
    DB_NAME() AS DatabaseName,
    grantee.name AS GranteeName,
    permission.class AS SecurableClassCode,
    permission.class_desc AS SecurableClass,
    CASE
        WHEN permission.class = 0 THEN DB_NAME()
        WHEN permission.class = 1 THEN secured_schema.name
        WHEN permission.class = 3 THEN schema_metadata.name
        ELSE NULL
    END AS SecurableSchema,
    CASE
        WHEN permission.class = 1 THEN secured_object.name
        WHEN permission.class = 3 THEN schema_metadata.name
        ELSE NULL
    END AS SecurableName,
    CASE
        WHEN permission.class = 1 THEN secured_object.type_desc
        WHEN permission.class = 3 THEN N'SCHEMA'
        ELSE permission.class_desc
    END AS SecurableType,
    permission.major_id AS SecurableMajorID,
    permission.minor_id AS SecurableMinorID,
    permission.permission_name AS PermissionName,
    permission.state AS PermissionStateCode,
    permission.state_desc AS PermissionState,
    grantor.name AS GrantorName
FROM sys.database_permissions AS permission
JOIN sys.database_principals AS grantee
  ON grantee.principal_id = permission.grantee_principal_id
LEFT JOIN sys.database_principals AS grantor
  ON grantor.principal_id = permission.grantor_principal_id
LEFT JOIN sys.all_objects AS secured_object
  ON permission.class = 1
 AND secured_object.object_id = permission.major_id
LEFT JOIN sys.schemas AS secured_schema
  ON secured_schema.schema_id = secured_object.schema_id
LEFT JOIN sys.schemas AS schema_metadata
  ON permission.class = 3
 AND schema_metadata.schema_id = permission.major_id
WHERE grantee.name = N'public'
ORDER BY permission.class, permission.major_id, permission.minor_id,
         permission.permission_name;

/* C1. Owners of the four Production and four TEST schemas. */
SELECT
    expected_schema.schema_name AS ExpectedSchemaName,
    schema_metadata.schema_id AS SchemaID,
    schema_metadata.name AS ActualSchemaName,
    owner_principal.name AS SchemaOwner,
    owner_principal.type_desc AS SchemaOwnerType,
    CASE WHEN schema_metadata.schema_id IS NULL THEN 0 ELSE 1 END AS SchemaVisibleAndPresent
FROM (VALUES
    (N'staging'), (N'etl'), (N'dw'), (N'mart'),
    (N'staging_test'), (N'etl_test'), (N'dw_test'), (N'mart_test')
) AS expected_schema(schema_name)
LEFT JOIN sys.schemas AS schema_metadata
  ON schema_metadata.name = expected_schema.schema_name
LEFT JOIN sys.database_principals AS owner_principal
  ON owner_principal.principal_id = schema_metadata.principal_id
ORDER BY expected_schema.schema_name;

/* C2. Database owner metadata for the current DataQualityDB context. */
SELECT
    database_metadata.name AS DatabaseName,
    database_metadata.owner_sid AS DatabaseOwnerSid,
    owner_principal.name AS DatabaseOwnerLogin,
    owner_principal.type_desc AS DatabaseOwnerType
FROM master.sys.databases AS database_metadata
LEFT JOIN master.sys.server_principals AS owner_principal
  ON owner_principal.sid = database_metadata.owner_sid
WHERE database_metadata.database_id = DB_ID();

/* C3. Owners of user objects in the eight relevant schemas; no table data is read. */
SELECT
    schema_metadata.name AS SchemaName,
    object_metadata.name AS ObjectName,
    object_metadata.type_desc AS ObjectType,
    object_metadata.principal_id AS ExplicitObjectOwnerPrincipalID,
    object_owner.name AS ExplicitObjectOwner,
    schema_owner.name AS SchemaOwner,
    COALESCE(object_owner.name, schema_owner.name) AS EffectiveMetadataOwner
FROM sys.schemas AS schema_metadata
JOIN sys.objects AS object_metadata
  ON object_metadata.schema_id = schema_metadata.schema_id
LEFT JOIN sys.database_principals AS object_owner
  ON object_owner.principal_id = object_metadata.principal_id
LEFT JOIN sys.database_principals AS schema_owner
  ON schema_owner.principal_id = schema_metadata.principal_id
WHERE schema_metadata.name IN (
    N'staging', N'etl', N'dw', N'mart',
    N'staging_test', N'etl_test', N'dw_test', N'mart_test'
)
  AND object_metadata.is_ms_shipped = 0
ORDER BY schema_metadata.name, object_metadata.name;

/* D1. Effective server/database permissions of THIS connection only. */
SELECT
    N'SERVER' AS PermissionScope,
    permission.permission_name AS PermissionName,
    permission.subentity_name AS SubentityName
FROM sys.fn_my_permissions(NULL, N'SERVER') AS permission
UNION ALL
SELECT
    N'DATABASE' AS PermissionScope,
    permission.permission_name AS PermissionName,
    permission.subentity_name AS SubentityName
FROM sys.fn_my_permissions(NULL, N'DATABASE') AS permission
ORDER BY PermissionScope, PermissionName, SubentityName;

/* D2. Effective schema permissions of THIS connection only. */
SELECT
    requested_schema.schema_name AS SchemaName,
    requested_permission.permission_name AS PermissionName,
    HAS_PERMS_BY_NAME(
        requested_schema.schema_name,
        N'SCHEMA',
        requested_permission.permission_name
    ) AS HasEffectivePermission
FROM (VALUES
    (N'staging'), (N'etl'), (N'dw'), (N'mart'),
    (N'staging_test'), (N'etl_test'), (N'dw_test'), (N'mart_test')
) AS requested_schema(schema_name)
CROSS JOIN (VALUES
    (N'SELECT'), (N'INSERT'), (N'UPDATE'), (N'DELETE'),
    (N'ALTER'), (N'CONTROL'), (N'EXECUTE'), (N'VIEW DEFINITION')
) AS requested_permission(permission_name)
ORDER BY requested_schema.schema_name, requested_permission.permission_name;

/* D3. Effective object permissions for visible user objects in relevant schemas.
   Run under etl_test_runner. Metadata-hidden objects are not represented here. */
SELECT
    schema_metadata.name AS SchemaName,
    object_metadata.name AS ObjectName,
    object_metadata.type_desc AS ObjectType,
    requested_permission.permission_name AS PermissionName,
    HAS_PERMS_BY_NAME(
        QUOTENAME(schema_metadata.name) + N'.' + QUOTENAME(object_metadata.name),
        N'OBJECT',
        requested_permission.permission_name
    ) AS HasEffectivePermission
FROM sys.schemas AS schema_metadata
JOIN sys.objects AS object_metadata
  ON object_metadata.schema_id = schema_metadata.schema_id
CROSS JOIN (VALUES
    (N'SELECT'), (N'INSERT'), (N'UPDATE'), (N'DELETE'),
    (N'ALTER'), (N'CONTROL'), (N'EXECUTE'), (N'REFERENCES'), (N'VIEW DEFINITION')
) AS requested_permission(permission_name)
WHERE schema_metadata.name IN (
    N'staging', N'etl', N'dw', N'mart',
    N'staging_test', N'etl_test', N'dw_test', N'mart_test'
)
  AND object_metadata.is_ms_shipped = 0
ORDER BY schema_metadata.name, object_metadata.name,
         requested_permission.permission_name;

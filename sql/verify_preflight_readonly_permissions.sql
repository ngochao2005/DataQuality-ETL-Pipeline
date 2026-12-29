/*
PREPARED / NOT EXECUTED

MANDATORY: connect directly to DataQualityDB as <PREFLIGHT_LOGIN> after the
database user has been created. This script never grants permissions.
Any failed, NULL, unavailable, or out-of-policy check means NOT VERIFIED.

SQL token and effective-permission checks describe this connection only.
They do not prove future Windows/AD membership, directory policy, or changes
made after this session was authenticated. DBA approval must cover those
external facts separately.
*/
USE [DataQualityDB];
GO

DECLARE @LoginName sysname = N'<PREFLIGHT_LOGIN>';
DECLARE @UserName sysname = N'<PREFLIGHT_USER>';
DECLARE @ProvisioningOperationID uniqueidentifier=NULL; -- Copy the approved plan operation ID.
IF DB_NAME() <> N'DataQualityDB' OR @LoginName=N'<PREFLIGHT_LOGIN>' OR @UserName=N'<PREFLIGHT_USER>'
    THROW 52000, 'Wrong database or unreplaced placeholders; NOT VERIFIED.', 1;
IF @ProvisioningOperationID IS NULL
    THROW 52036, 'Provisioning operation ID is missing; NOT VERIFIED.', 1;

DECLARE @OriginalLogin sysname = ORIGINAL_LOGIN();
DECLARE @CurrentLogin sysname = SUSER_SNAME();
DECLARE @CurrentUser sysname = USER_NAME();
IF @OriginalLogin IS NULL OR @CurrentLogin IS NULL OR @CurrentUser IS NULL
    THROW 52001, 'Session identity is unavailable; NOT VERIFIED.', 1;
IF @OriginalLogin <> @LoginName OR @CurrentLogin <> @LoginName OR @CurrentUser <> @UserName
    THROW 52002, 'This is not the required direct target-login session; NOT VERIFIED.', 1;

SELECT DB_NAME() AS CurrentDatabase,
       SUSER_SNAME() AS CurrentLogin,
       ORIGINAL_LOGIN() AS OriginalLogin,
       USER_NAME() AS DatabaseUser,
       @ProvisioningOperationID AS ProvisioningOperationID;

DECLARE @LoginSid varbinary(85), @UserSid varbinary(85), @Disabled bit;
SELECT @LoginSid=sid, @Disabled=is_disabled
FROM sys.server_principals WHERE name=@LoginName AND type IN ('S','U');
SELECT @UserSid=sid FROM sys.database_principals WHERE name=@UserName AND type IN ('S','U');
IF @LoginSid IS NULL OR @UserSid IS NULL OR @LoginSid<>@UserSid
    THROW 52003, 'Login/user is absent or SID mapping differs; NOT VERIFIED.', 1;
IF @Disabled IS NULL OR @Disabled=1
    THROW 52004, 'Login disabled state is unsafe or unavailable; NOT VERIFIED.', 1;

/* These are token inventories, not an independent AD directory audit. */
SELECT name, type, usage, sid FROM sys.login_token ORDER BY type, name;
SELECT name, type, usage, sid FROM sys.user_token ORDER BY type, name;
SELECT N'SERVER_LOGIN_TOKEN' AS TokenScope,name,type,usage,sid
FROM sys.login_token WHERE type=N'WINDOWS GROUP';
SELECT N'DATABASE_USER_TOKEN' AS TokenScope,name,type,usage,sid
FROM sys.user_token WHERE type=N'WINDOWS GROUP';
IF NOT EXISTS (SELECT 1 FROM sys.login_token WHERE name=@LoginName)
    THROW 52005, 'Target login is absent from the login token; NOT VERIFIED.', 1;
IF NOT EXISTS (SELECT 1 FROM sys.user_token WHERE name=@UserName)
    THROW 52006, 'Mapped database user is absent from the user token; NOT VERIFIED.', 1;

/* Reject direct and token-inherited server role membership, including custom roles. */
IF EXISTS (
    SELECT 1
    FROM sys.server_role_members rm
    JOIN sys.server_principals role_principal ON role_principal.principal_id=rm.role_principal_id
    JOIN sys.server_principals member_principal ON member_principal.principal_id=rm.member_principal_id
    JOIN sys.login_token token_principal ON token_principal.principal_id=member_principal.principal_id
)
    THROW 52007, 'Direct or token-inherited server role membership exists; NOT VERIFIED.', 1;

/* Reject direct and token-inherited database roles, including db_datareader and custom roles. */
IF EXISTS (
    SELECT 1
    FROM sys.database_role_members rm
    JOIN sys.database_principals role_principal ON role_principal.principal_id=rm.role_principal_id
    JOIN sys.database_principals member_principal ON member_principal.principal_id=rm.member_principal_id
    JOIN sys.user_token token_principal ON token_principal.principal_id=member_principal.principal_id
    WHERE role_principal.name<>N'public'
)
    THROW 52008, 'Direct or token-inherited database role membership exists, including broad/custom roles; NOT VERIFIED.', 1;

IF IS_MEMBER(N'db_datareader') IS NULL OR IS_MEMBER(N'db_datareader')<>0
    THROW 52009, 'db_datareader membership is present or could not be verified; NOT VERIFIED.', 1;
IF IS_MEMBER(N'db_datawriter') IS NULL OR IS_MEMBER(N'db_datawriter')<>0
    THROW 52010, 'db_datawriter membership is present or could not be verified; NOT VERIFIED.', 1;
IF IS_MEMBER(N'db_owner') IS NULL OR IS_MEMBER(N'db_owner')<>0
    THROW 52011, 'db_owner membership is present or could not be verified; NOT VERIFIED.', 1;
IF IS_MEMBER(N'db_ddladmin') IS NULL OR IS_MEMBER(N'db_ddladmin')<>0
    THROW 52012, 'db_ddladmin membership is present or could not be verified; NOT VERIFIED.', 1;

/* Enumerate all effective server/database permissions, including role/group inheritance. */
SELECT N'SERVER' AS PermissionScope, permission_name, subentity_name
FROM sys.fn_my_permissions(NULL, 'SERVER')
UNION ALL
SELECT N'DATABASE', permission_name, subentity_name
FROM sys.fn_my_permissions(NULL, 'DATABASE');

IF EXISTS (
    SELECT 1 FROM sys.fn_my_permissions(NULL, 'SERVER') p
    WHERE p.permission_name NOT IN (N'CONNECT SQL', N'VIEW ANY DATABASE')
)
    THROW 52013, 'Effective server permission exceeds the limited login baseline; NOT VERIFIED.', 1;
IF EXISTS (
    SELECT 1 FROM sys.fn_my_permissions(NULL, 'DATABASE') p
    WHERE p.permission_name<>N'CONNECT'
)
    THROW 52014, 'Effective database-wide permission exists beyond CONNECT; NOT VERIFIED.', 1;
IF HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'SELECT') IS NULL
    THROW 52015, 'Database-level SELECT permission could not be evaluated; NOT VERIFIED.', 1;
IF HAS_PERMS_BY_NAME(DB_NAME(), 'DATABASE', 'SELECT')=1
    THROW 52016, 'Effective database-wide SELECT permission exists; NOT VERIFIED.', 1;

DECLARE @Schemas TABLE (SchemaName sysname PRIMARY KEY);
INSERT INTO @Schemas(SchemaName)
SELECT name FROM sys.schemas WHERE name NOT IN (N'sys',N'INFORMATION_SCHEMA');
IF NOT EXISTS (SELECT 1 FROM @Schemas WHERE SchemaName=N'dbo')
    THROW 52017, 'dbo schema is not visible; NOT VERIFIED.', 1;

/* Schema-level grants are broader than the approved object allowlist and are forbidden. */
DECLARE @SchemaName sysname, @SchemaPermission sysname, @SchemaCheck int;
DECLARE schema_cursor CURSOR LOCAL FAST_FORWARD FOR SELECT SchemaName FROM @Schemas;
OPEN schema_cursor;
FETCH NEXT FROM schema_cursor INTO @SchemaName;
WHILE @@FETCH_STATUS=0
BEGIN
    DECLARE schema_permission_cursor CURSOR LOCAL FAST_FORWARD FOR
        SELECT permission_name FROM sys.fn_builtin_permissions(N'SCHEMA');
    OPEN schema_permission_cursor;
    FETCH NEXT FROM schema_permission_cursor INTO @SchemaPermission;
    WHILE @@FETCH_STATUS=0
    BEGIN
        SELECT @SchemaCheck=HAS_PERMS_BY_NAME(@SchemaName, 'SCHEMA', @SchemaPermission);
        IF @SchemaCheck IS NULL
        BEGIN
            CLOSE schema_permission_cursor; DEALLOCATE schema_permission_cursor;
            CLOSE schema_cursor; DEALLOCATE schema_cursor;
            THROW 52018, 'Schema permission could not be evaluated; NOT VERIFIED.', 1;
        END;
        IF @SchemaCheck=1
        BEGIN
            CLOSE schema_permission_cursor; DEALLOCATE schema_permission_cursor;
            CLOSE schema_cursor; DEALLOCATE schema_cursor;
            THROW 52019, 'Effective schema-level permission exceeds the object allowlist; NOT VERIFIED.', 1;
        END;
        FETCH NEXT FROM schema_permission_cursor INTO @SchemaPermission;
    END;
    CLOSE schema_permission_cursor; DEALLOCATE schema_permission_cursor;
    FETCH NEXT FROM schema_cursor INTO @SchemaName;
END;
CLOSE schema_cursor; DEALLOCATE schema_cursor;

DECLARE @ApprovedObjects TABLE (
    SchemaName sysname NOT NULL,
    ObjectName sysname NOT NULL,
    PRIMARY KEY (SchemaName,ObjectName)
);
INSERT INTO @ApprovedObjects VALUES
    (N'staging_test',N'RawRetailTransactions'),
    (N'staging_test',N'vw_TestRawRetailTransactions'),
    (N'etl_test',N'ETLExecutionLog'),
    (N'etl_test',N'ETLSourceFiles'),
    (N'etl_test',N'ETLDataQualityResults'),
    (N'etl_test',N'ETLRejectRecords'),
    (N'etl_test',N'ETLRejectCorrections'),
    (N'etl_test',N'ETLDuplicateRecords'),
    (N'etl_test',N'ETLBusinessExceptions'),
    (N'dw_test',N'DimDate'),
    (N'dw_test',N'DimCustomer'),
    (N'dw_test',N'DimCountry'),
    (N'dw_test',N'DimProductService'),
    (N'dw_test',N'FactRetailTransactions'),
    (N'mart_test',N'vw_ETLRunMonitoring'),
    (N'mart_test',N'vw_DataQualityMonitoring'),
    (N'mart_test',N'vw_DailySalesSummary'),
    (N'mart_test',N'vw_ProductSalesSummary'),
    (N'mart_test',N'vw_CountrySalesSummary'),
    (N'mart_test',N'vw_DataQualitySummary');

/* Enumerate every visible non-system object in every non-system schema,
   including dbo and schemas outside the project schema names. */
DECLARE @ObservedObjects TABLE (
    SchemaName sysname NOT NULL,
    ObjectName sysname NOT NULL,
    ObjectType char(2) NOT NULL,
    EffectiveSelect int NULL,
    PRIMARY KEY (SchemaName,ObjectName)
);
INSERT INTO @ObservedObjects (SchemaName,ObjectName,ObjectType,EffectiveSelect)
SELECT s.name,o.name,o.type,
       HAS_PERMS_BY_NAME(QUOTENAME(s.name)+N'.'+QUOTENAME(o.name), 'OBJECT', 'SELECT')
FROM sys.objects o
JOIN sys.schemas s ON s.schema_id=o.schema_id
WHERE o.is_ms_shipped=0
  AND s.name NOT IN (N'sys',N'INFORMATION_SCHEMA');

IF EXISTS (
    SELECT 1 FROM @ApprovedObjects a
    LEFT JOIN @ObservedObjects o
      ON o.SchemaName=a.SchemaName AND o.ObjectName=a.ObjectName
    WHERE o.ObjectName IS NULL
)
    THROW 52035, 'An approved TEST object is not visible to this direct session; NOT VERIFIED.', 1;

IF EXISTS (SELECT 1 FROM @ObservedObjects WHERE EffectiveSelect IS NULL)
    THROW 52020, 'Effective object SELECT could not be evaluated; NOT VERIFIED.', 1;
IF EXISTS (
    SELECT 1 FROM @ObservedObjects o
    WHERE o.SchemaName IN (N'staging',N'etl',N'dw',N'mart') AND o.EffectiveSelect=1
)
    THROW 52021, 'Effective SELECT exists on a Production table or view; NOT VERIFIED.', 1;
IF EXISTS (
    SELECT 1 FROM @ObservedObjects o
    WHERE o.EffectiveSelect=1
      AND NOT EXISTS (
          SELECT 1 FROM @ApprovedObjects a
          WHERE a.SchemaName=o.SchemaName AND a.ObjectName=o.ObjectName
      )
)
    THROW 52022, 'Effective SELECT exists outside the approved 20-object TEST allowlist, including dbo or another user schema; NOT VERIFIED.', 1;

/* Reject every other effective permission on each visible scoped object. */
IF EXISTS (
    SELECT 1
    FROM @ObservedObjects o
    CROSS APPLY sys.fn_my_permissions(QUOTENAME(o.SchemaName)+N'.'+QUOTENAME(o.ObjectName),'OBJECT') p
    WHERE o.SchemaName IN (N'staging',N'etl',N'dw',N'mart')
)
    THROW 52023, 'Effective permission exists on a Production object; NOT VERIFIED.', 1;
IF EXISTS (
    SELECT 1
    FROM @ObservedObjects o
    CROSS APPLY sys.fn_my_permissions(QUOTENAME(o.SchemaName)+N'.'+QUOTENAME(o.ObjectName),'OBJECT') p
    WHERE p.permission_name<>N'SELECT' OR NOT EXISTS (
          SELECT 1 FROM @ApprovedObjects a
          WHERE a.SchemaName=o.SchemaName AND a.ObjectName=o.ObjectName
      )
)
    THROW 52024, 'Effective non-SELECT object permission or out-of-allowlist object permission exists; NOT VERIFIED.', 1;

/* Executable objects are not in the table/view allowlist; any effective
   object permission on a procedure, function, synonym, or sequence is forbidden. */
IF EXISTS (
    SELECT 1
    FROM sys.objects o
    JOIN sys.schemas s ON s.schema_id=o.schema_id
    CROSS APPLY sys.fn_my_permissions(QUOTENAME(s.name)+N'.'+QUOTENAME(o.name),'OBJECT') p
    WHERE s.name NOT IN (N'sys',N'INFORMATION_SCHEMA')
      AND o.is_ms_shipped=0
      AND o.type IN ('P','PC','FN','IF','TF','FS','FT','SN','SO')
)
    THROW 52027, 'Effective permission exists on a non-allowlisted executable or indirect object; NOT VERIFIED.', 1;

/* Check column-level access explicitly; object-level absence does not imply no SELECT. */
DECLARE @ObservedColumns TABLE (
    SchemaName sysname NOT NULL,
    ObjectName sysname NOT NULL,
    ColumnName sysname NOT NULL,
    EffectiveSelect int NULL
);
INSERT INTO @ObservedColumns (SchemaName,ObjectName,ColumnName,EffectiveSelect)
SELECT o.SchemaName,o.ObjectName,c.name,
       HAS_PERMS_BY_NAME(QUOTENAME(o.SchemaName)+N'.'+QUOTENAME(o.ObjectName),
                         'OBJECT','SELECT',c.name,'COLUMN')
FROM @ObservedObjects o
JOIN sys.objects catalog_object
  ON catalog_object.name=o.ObjectName
JOIN sys.schemas catalog_schema
  ON catalog_schema.schema_id=catalog_object.schema_id
 AND catalog_schema.name=o.SchemaName
JOIN sys.columns c ON c.object_id=catalog_object.object_id;

IF EXISTS (SELECT 1 FROM @ObservedColumns WHERE EffectiveSelect IS NULL)
    THROW 52025, 'Effective column SELECT could not be evaluated; NOT VERIFIED.', 1;
IF EXISTS (
    SELECT 1 FROM @ObservedColumns c
    WHERE c.EffectiveSelect=1
      AND NOT EXISTS (SELECT 1 FROM @ApprovedObjects a
                          WHERE a.SchemaName=c.SchemaName AND a.ObjectName=c.ObjectName))
)
    THROW 52026, 'Effective column SELECT exists outside the approved 20-object TEST allowlist; NOT VERIFIED.', 1;

SELECT SchemaName,ObjectName,ObjectType,EffectiveSelect
FROM @ObservedObjects
WHERE SchemaName IN (N'staging_test',N'etl_test',N'dw_test',N'mart_test')
ORDER BY SchemaName,ObjectName;

PRINT 'DIRECT_TARGET_CHECKS_PASS for this session only. This is not proof of external AD policy, future token state, or independent DBA approval.';
GO

/*
PREPARED / NOT EXECUTED — REVIEW-ONLY PLAN GENERATOR

This script performs catalog reads and prints a proposed CREATE USER statement
and exact TEST-object GRANT statements. It executes neither statement and does
not report provisioning success. The DBA must keep the operation ID and before/
after evidence in an independent approved change record.

The login must already have been provisioned by the DBA's secure process.
The DBA-supplied SID below is an equality input, not proof of DBA approval.
*/
USE [master];
GO

IF DB_NAME() <> N'master'
    THROW 51000, 'Server principal checks must run in master; NOT VERIFIED.', 1;

DECLARE @LoginName sysname = N'<PREFLIGHT_LOGIN>';
DECLARE @DbaApprovedLoginSid varbinary(85) = NULL; -- Set only after separate DBA approval-record review.
DECLARE @ProvisioningOperationID uniqueidentifier = NEWID();

IF @LoginName=N'<PREFLIGHT_LOGIN>'
    THROW 51001, 'Replace <PREFLIGHT_LOGIN>; NOT VERIFIED.', 1;
IF @DbaApprovedLoginSid IS NULL
    THROW 51002, 'DBA-attested SID is missing; principal provenance is NOT VERIFIED.', 1;
IF NOT EXISTS (
    SELECT 1 FROM sys.server_principals
    WHERE name=@LoginName AND type IN ('S','U') AND is_disabled=0
      AND sid=@DbaApprovedLoginSid
)
    THROW 51003, 'Login is absent, disabled, wrong-type, or SID differs from independent DBA approval; stop.', 1;

IF EXISTS (
    SELECT 1
    FROM sys.server_role_members rm
    JOIN sys.server_principals m ON m.principal_id=rm.member_principal_id
    WHERE m.name=@LoginName
)
    THROW 51004, 'Existing direct server-role membership requires DBA review; stop.', 1;

IF EXISTS (
    SELECT 1 FROM sys.server_permissions p
    JOIN sys.server_principals m ON m.principal_id=p.grantee_principal_id
    WHERE m.name=@LoginName
      AND NOT (p.permission_name=N'CONNECT SQL' AND p.state=N'G')
)
    THROW 51005, 'Existing explicit server permission requires DBA review; stop.', 1;
GO

USE [DataQualityDB];
GO

IF DB_NAME()<>N'DataQualityDB'
    THROW 51006, 'Database checks must run in DataQualityDB; NOT VERIFIED.', 1;

DECLARE @LoginName sysname=N'<PREFLIGHT_LOGIN>';
DECLARE @UserName sysname=N'<PREFLIGHT_USER>';
DECLARE @DbaApprovedLoginSid varbinary(85)=NULL; -- Repeat SID from the independent approval record.
DECLARE @ProvisioningOperationID uniqueidentifier=NEWID();

IF @LoginName=N'<PREFLIGHT_LOGIN>' OR @UserName=N'<PREFLIGHT_USER>'
    THROW 51007, 'Replace both principal placeholders; NOT VERIFIED.', 1;
IF @DbaApprovedLoginSid IS NULL
    THROW 51008, 'DBA-attested SID is missing; principal provenance is NOT VERIFIED.', 1;
IF NOT EXISTS (
    SELECT 1 FROM sys.server_principals
    WHERE name=@LoginName AND type IN ('S','U') AND is_disabled=0
      AND sid=@DbaApprovedLoginSid
)
    THROW 51009, 'Login is absent, disabled, wrong-type, or SID differs from independent DBA approval; stop.', 1;

IF EXISTS (SELECT 1 FROM sys.database_principals WHERE name=@UserName)
    THROW 51010, 'Database user already exists. Do not reuse it; inspect provenance manually and stop.', 1;
IF EXISTS (
    SELECT 1 FROM sys.database_principals p
    WHERE p.sid=@DbaApprovedLoginSid
)
    THROW 51011, 'A database principal already maps to the approved login SID; inspect and stop.', 1;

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

IF EXISTS (
    SELECT 1 FROM @ApprovedObjects a
    LEFT JOIN sys.schemas s ON s.name=a.SchemaName
    LEFT JOIN sys.objects o ON o.schema_id=s.schema_id AND o.name=a.ObjectName AND o.type IN ('U','V')
    WHERE o.object_id IS NULL
)
    THROW 51012, 'An approved object is missing, invisible, or not a table/view; NOT VERIFIED.', 1;

DECLARE @Plan nvarchar(max)=N'';
SET @Plan=N'USE [DataQualityDB];'
    +CHAR(13)+CHAR(10)
    +N'IF DB_NAME() <> N''DataQualityDB'' THROW 51020, N''Wrong database context; NOT VERIFIED.'', 1;'
    +CHAR(13)+CHAR(10)
    +N'CREATE USER '+QUOTENAME(@UserName)+N' FOR LOGIN '+QUOTENAME(@LoginName)+N';';
SELECT @Plan=@Plan+CHAR(13)+CHAR(10)
    +N'GRANT SELECT ON '+QUOTENAME(a.SchemaName)+N'.'+QUOTENAME(a.ObjectName)
    +N' TO '+QUOTENAME(@UserName)+N';'
FROM @ApprovedObjects a;

SELECT @ProvisioningOperationID AS ProvisioningOperationID,
       SYSUTCDATETIME() AS PlanGeneratedAtUtc,
       @LoginName AS TargetLogin,
       @DbaApprovedLoginSid AS DbaAttestedLoginSid,
       @UserName AS ProposedDatabaseUser,
       N'PLAN ONLY — NOT PROVISIONED' AS ProvisioningState;
PRINT @Plan;
PRINT 'No CREATE USER or GRANT was executed. Preserve this operation ID in the approved DBA change record.';
GO

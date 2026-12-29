/*
DBA-SIDE READ-ONLY SECURITY/METADATA AUDIT. NOT EXECUTED BY PROJECT TESTS.
Run under an independently authorized sysadmin context. This script changes
no principal, role, permission, or database object.

Populate operation/evidence IDs, the independently approved SID, and the
captured direct-session login_token/user_token SID rows from retained evidence.
An empty/incomplete input or any catalog coverage failure means NOT VERIFIED.
*/
USE [master];

DECLARE @LoginName sysname=N'<PREFLIGHT_LOGIN>';
DECLARE @UserName sysname=N'<PREFLIGHT_USER>';
DECLARE @DbaApprovedLoginSid varbinary(85)=NULL;
DECLARE @ProvisioningOperationID uniqueidentifier=NULL;
DECLARE @DirectVerifierEvidenceID nvarchar(200)=NULL;
DECLARE @TokenEvidenceID nvarchar(200)=NULL;

DECLARE @TokenPrincipals TABLE (
    TokenScope varchar(8) NOT NULL,
    PrincipalName sysname NOT NULL,
    PrincipalSid varbinary(85) NOT NULL,
    PRIMARY KEY (TokenScope,PrincipalSid)
);
/* DBA: enter every retained row from both target-session token result sets. */
-- INSERT INTO @TokenPrincipals(TokenScope,PrincipalName,PrincipalSid) VALUES
-- ('SERVER',N'<token principal>',0x<sid bytes>),
-- ('DATABASE',N'<token principal>',0x<sid bytes>);

IF DB_NAME()<>N'master'
    THROW 53000, 'DBA audit must start in master; NOT VERIFIED.', 1;
IF IS_SRVROLEMEMBER(N'sysadmin') IS NULL OR IS_SRVROLEMEMBER(N'sysadmin')<>1
BEGIN
    SELECT N'NOT VERIFIED' AS DbaAuditState,
           N'Independent sysadmin metadata visibility is required.' AS Reason;
    RETURN;
END;
IF @LoginName=N'<PREFLIGHT_LOGIN>' OR @UserName=N'<PREFLIGHT_USER>'
   OR @DbaApprovedLoginSid IS NULL OR @ProvisioningOperationID IS NULL
   OR @DirectVerifierEvidenceID IS NULL OR @TokenEvidenceID IS NULL
   OR NOT EXISTS (SELECT 1 FROM @TokenPrincipals)
BEGIN
    SELECT N'NOT VERIFIED' AS DbaAuditState,
           N'Principal, approved SID, operation/evidence IDs, or captured token rows are incomplete.' AS Reason;
    RETURN;
END;

USE [DataQualityDB];

IF DB_NAME()<>N'DataQualityDB'
    THROW 53001, 'DBA audit database context is wrong; NOT VERIFIED.', 1;
IF IS_SRVROLEMEMBER(N'sysadmin') IS NULL OR IS_SRVROLEMEMBER(N'sysadmin')<>1
   OR IS_MEMBER(N'db_owner') IS NULL OR IS_MEMBER(N'db_owner')<>1
    THROW 53002, 'DBA metadata/security visibility is incomplete; NOT VERIFIED.', 1;
IF @LoginName=N'<PREFLIGHT_LOGIN>' OR @UserName=N'<PREFLIGHT_USER>'
   OR @DbaApprovedLoginSid IS NULL OR @ProvisioningOperationID IS NULL
   OR @DirectVerifierEvidenceID IS NULL OR @TokenEvidenceID IS NULL
   OR NOT EXISTS (SELECT 1 FROM @TokenPrincipals)
    THROW 53003, 'Principal, approved SID, operation/evidence IDs, or captured token rows are incomplete; NOT VERIFIED.', 1;

DECLARE @LoginPrincipalID int, @UserPrincipalID int, @LoginSid varbinary(85),
        @UserSid varbinary(85), @LoginDisabled bit;
SELECT @LoginPrincipalID=principal_id,@LoginSid=sid,@LoginDisabled=is_disabled
FROM master.sys.server_principals
WHERE name=@LoginName AND type IN ('S','U') AND is_disabled=0;
SELECT @UserPrincipalID=principal_id,@UserSid=sid
FROM sys.database_principals WHERE name=@UserName AND type IN ('S','U');
IF @LoginPrincipalID IS NULL OR @UserPrincipalID IS NULL OR @LoginDisabled<>0
   OR @LoginSid<>@DbaApprovedLoginSid OR @LoginSid<>@UserSid
    THROW 53004, 'Login/user enabled state, identity, or SID mapping differs from approval evidence; NOT VERIFIED.', 1;
IF NOT EXISTS (SELECT 1 FROM @TokenPrincipals WHERE TokenScope='SERVER' AND PrincipalSid=@LoginSid)
   OR NOT EXISTS (SELECT 1 FROM @TokenPrincipals WHERE TokenScope='DATABASE' AND PrincipalSid=@UserSid)
    THROW 53005, 'Captured direct-session tokens do not contain the approved login/user SIDs; NOT VERIFIED.', 1;

DECLARE @RelevantServerPrincipals TABLE (PrincipalID int PRIMARY KEY);
INSERT INTO @RelevantServerPrincipals
SELECT @LoginPrincipalID
UNION
SELECT p.principal_id
FROM master.sys.server_principals p
JOIN @TokenPrincipals t ON t.TokenScope='SERVER' AND t.PrincipalSid=p.sid;
INSERT INTO @RelevantServerPrincipals
SELECT DISTINCT rm.role_principal_id
FROM master.sys.server_role_members rm
JOIN @RelevantServerPrincipals m ON m.PrincipalID=rm.member_principal_id
WHERE NOT EXISTS (SELECT 1 FROM @RelevantServerPrincipals r WHERE r.PrincipalID=rm.role_principal_id);

DECLARE @RelevantDatabasePrincipals TABLE (PrincipalID int PRIMARY KEY);
INSERT INTO @RelevantDatabasePrincipals
SELECT @UserPrincipalID
UNION
SELECT p.principal_id
FROM sys.database_principals p
JOIN @TokenPrincipals t ON t.TokenScope='DATABASE' AND t.PrincipalSid=p.sid;
INSERT INTO @RelevantDatabasePrincipals
SELECT DISTINCT rm.role_principal_id
FROM sys.database_role_members rm
JOIN @RelevantDatabasePrincipals m ON m.PrincipalID=rm.member_principal_id
WHERE NOT EXISTS (SELECT 1 FROM @RelevantDatabasePrincipals r WHERE r.PrincipalID=rm.role_principal_id);

DECLARE @ApprovedObjects TABLE (SchemaName sysname NOT NULL,ObjectName sysname NOT NULL,
    PRIMARY KEY(SchemaName,ObjectName));
INSERT INTO @ApprovedObjects VALUES
 (N'staging_test',N'RawRetailTransactions'),(N'staging_test',N'vw_TestRawRetailTransactions'),
 (N'etl_test',N'ETLExecutionLog'),(N'etl_test',N'ETLSourceFiles'),
 (N'etl_test',N'ETLDataQualityResults'),(N'etl_test',N'ETLRejectRecords'),
 (N'etl_test',N'ETLRejectCorrections'),(N'etl_test',N'ETLDuplicateRecords'),
 (N'etl_test',N'ETLBusinessExceptions'),(N'dw_test',N'DimDate'),
 (N'dw_test',N'DimCustomer'),(N'dw_test',N'DimCountry'),
 (N'dw_test',N'DimProductService'),(N'dw_test',N'FactRetailTransactions'),
 (N'mart_test',N'vw_ETLRunMonitoring'),(N'mart_test',N'vw_DataQualityMonitoring'),
 (N'mart_test',N'vw_DailySalesSummary'),(N'mart_test',N'vw_ProductSalesSummary'),
 (N'mart_test',N'vw_CountrySalesSummary'),(N'mart_test',N'vw_DataQualitySummary');

DECLARE @UnexpectedServerPermissionCount int;
SELECT @UnexpectedServerPermissionCount=COUNT(*)
FROM master.sys.server_permissions p
JOIN @RelevantServerPrincipals r ON r.PrincipalID=p.grantee_principal_id
WHERE NOT (p.permission_name=N'CONNECT SQL' AND p.state=N'G');
DECLARE @RelevantServerRoleMembershipCount int;
SELECT @RelevantServerRoleMembershipCount=COUNT(*)
FROM master.sys.server_role_members rm
JOIN @RelevantServerPrincipals r ON r.PrincipalID=rm.member_principal_id;

DECLARE @UnexpectedDatabasePermissionCount int;
SELECT @UnexpectedDatabasePermissionCount=COUNT(*)
FROM sys.database_permissions p
JOIN @RelevantDatabasePrincipals r ON r.PrincipalID=p.grantee_principal_id
LEFT JOIN sys.objects o ON p.class=1 AND o.object_id=p.major_id
LEFT JOIN sys.schemas s ON s.schema_id=o.schema_id
WHERE NOT (
    p.class=0 AND p.permission_name=N'CONNECT' AND p.state=N'G'
    OR p.class=1 AND p.minor_id=0 AND p.permission_name=N'SELECT' AND p.state=N'G'
       AND EXISTS (SELECT 1 FROM @ApprovedObjects a WHERE a.SchemaName=s.name AND a.ObjectName=o.name)
) AND NOT (p.class=1 AND o.is_ms_shipped=1);
DECLARE @RelevantDatabaseRoleMembershipCount int;
SELECT @RelevantDatabaseRoleMembershipCount=COUNT(*)
FROM sys.database_role_members rm
JOIN @RelevantDatabasePrincipals r ON r.PrincipalID=rm.member_principal_id
JOIN sys.database_principals role_principal ON role_principal.principal_id=rm.role_principal_id
WHERE role_principal.name<>N'public';
DECLARE @RelevantOwnershipCount int;
SELECT @RelevantOwnershipCount=COUNT(*)
FROM sys.schemas s
JOIN @RelevantDatabasePrincipals r ON r.PrincipalID=s.principal_id;
SELECT @RelevantOwnershipCount=@RelevantOwnershipCount+COUNT(*)
FROM sys.objects o
JOIN @RelevantDatabasePrincipals r ON r.PrincipalID=o.principal_id
WHERE o.is_ms_shipped=0;
IF EXISTS (
    SELECT 1 FROM master.sys.databases d
    JOIN @TokenPrincipals t ON t.TokenScope='SERVER' AND t.PrincipalSid=d.owner_sid
    WHERE d.name=DB_NAME()
)
    SET @RelevantOwnershipCount=@RelevantOwnershipCount+1;

/* Evidence result sets: all correlated principal rows, role memberships, and permission rows. */
SELECT @ProvisioningOperationID AS ProvisioningOperationID,
       SYSUTCDATETIME() AS AuditCapturedAtUtc,
       @DirectVerifierEvidenceID AS DirectVerifierEvidenceID,
       @TokenEvidenceID AS TokenEvidenceID,
       @LoginName AS TargetLogin,@UserName AS TargetUser,
       @LoginSid AS LoginSid,@UserSid AS UserSid,@LoginDisabled AS IsDisabled;
SELECT t.TokenScope,t.PrincipalName,t.PrincipalSid,
       sp.name AS MatchingServerPrincipal,dp.name AS MatchingDatabasePrincipal
FROM @TokenPrincipals t
LEFT JOIN master.sys.server_principals sp ON sp.sid=t.PrincipalSid
LEFT JOIN sys.database_principals dp ON dp.sid=t.PrincipalSid
ORDER BY t.TokenScope,t.PrincipalName;
SELECT principal_id,name,type_desc,sid,is_disabled
FROM master.sys.server_principals ORDER BY principal_id;
SELECT principal_id,name,type_desc,sid
FROM sys.database_principals ORDER BY principal_id;
SELECT rm.*,role_principal.name AS RoleName,member_principal.name AS MemberName
FROM master.sys.server_role_members rm
JOIN master.sys.server_principals role_principal ON role_principal.principal_id=rm.role_principal_id
JOIN master.sys.server_principals member_principal ON member_principal.principal_id=rm.member_principal_id
WHERE EXISTS (SELECT 1 FROM @RelevantServerPrincipals r WHERE r.PrincipalID=rm.member_principal_id);
SELECT rm.*,role_principal.name AS RoleName,member_principal.name AS MemberName
FROM sys.database_role_members rm
JOIN sys.database_principals role_principal ON role_principal.principal_id=rm.role_principal_id
JOIN sys.database_principals member_principal ON member_principal.principal_id=rm.member_principal_id
WHERE EXISTS (SELECT 1 FROM @RelevantDatabasePrincipals r WHERE r.PrincipalID=rm.member_principal_id);
SELECT p.*,grantee.name AS GranteeName,grantor.name AS GrantorName
FROM master.sys.server_permissions p
JOIN master.sys.server_principals grantee ON grantee.principal_id=p.grantee_principal_id
JOIN master.sys.server_principals grantor ON grantor.principal_id=p.grantor_principal_id
WHERE EXISTS (SELECT 1 FROM @RelevantServerPrincipals r WHERE r.PrincipalID=p.grantee_principal_id);
SELECT p.*,grantee.name AS GranteeName,grantor.name AS GrantorName,
       s.name AS SchemaName,o.name AS ObjectName
FROM sys.database_permissions p
JOIN sys.database_principals grantee ON grantee.principal_id=p.grantee_principal_id
JOIN sys.database_principals grantor ON grantor.principal_id=p.grantor_principal_id
LEFT JOIN sys.objects o ON p.class=1 AND o.object_id=p.major_id
LEFT JOIN sys.schemas s ON s.schema_id=o.schema_id
WHERE EXISTS (SELECT 1 FROM @RelevantDatabasePrincipals r WHERE r.PrincipalID=p.grantee_principal_id);
SELECT s.name AS SchemaName,o.name AS ObjectName,o.type_desc
FROM sys.schemas s JOIN sys.objects o ON o.schema_id=s.schema_id
WHERE s.name NOT IN (N'sys',N'INFORMATION_SCHEMA') AND o.is_ms_shipped=0
ORDER BY s.name,o.name;
SELECT class_desc,permission_name,type,covering_permission_name,parent_class_desc
FROM sys.fn_builtin_permissions(DEFAULT)
ORDER BY class_desc,permission_name;

DECLARE @DbaAuditState nvarchar(30)=N'DBA_AUDIT_PASS';
IF @UnexpectedServerPermissionCount<>0 OR @RelevantServerRoleMembershipCount<>0
   OR @UnexpectedDatabasePermissionCount<>0 OR @RelevantDatabaseRoleMembershipCount<>0
   OR @RelevantOwnershipCount<>0
    SET @DbaAuditState=N'NOT VERIFIED';
SELECT @DbaAuditState AS DbaAuditState,
       @UnexpectedServerPermissionCount AS UnexpectedServerPermissionCount,
       @RelevantServerRoleMembershipCount AS RelevantServerRoleMembershipCount,
       @UnexpectedDatabasePermissionCount AS UnexpectedDatabasePermissionCount,
       @RelevantDatabaseRoleMembershipCount AS RelevantDatabaseRoleMembershipCount,
       @RelevantOwnershipCount AS RelevantOwnershipCount,
       @ProvisioningOperationID AS ProvisioningOperationID,
       @DirectVerifierEvidenceID AS DirectVerifierEvidenceID,
       @TokenEvidenceID AS TokenEvidenceID;
GO

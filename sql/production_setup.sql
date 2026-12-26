/*
PRODUCTION setup for DataQualityDB

This script creates missing objects only. It contains no DROP, TRUNCATE,
database backup/restore, or production data deletion statements.

Prerequisite:
- Connect to DataQualityDB explicitly.
- Review every object before execution.
*/

USE [DataQualityDB];
GO

IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'staging') EXEC('CREATE SCHEMA [staging]');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'etl') EXEC('CREATE SCHEMA [etl]');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'dw') EXEC('CREATE SCHEMA [dw]');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'mart') EXEC('CREATE SCHEMA [mart]');
GO

IF OBJECT_ID('staging.RawRetailTransactions', 'U') IS NULL
CREATE TABLE staging.RawRetailTransactions (
    RawRecordID bigint IDENTITY(1,1) NOT NULL,
    SourceFileID bigint NOT NULL,
    ETLRunID uniqueidentifier NOT NULL,
    SourceSheet nvarchar(100) NOT NULL,
    SourceRowNumber bigint NOT NULL,
    InvoiceRaw nvarchar(100) NULL,
    StockCodeRaw nvarchar(100) NULL,
    DescriptionRaw nvarchar(500) NULL,
    QuantityRaw nvarchar(100) NULL,
    InvoiceDateRaw nvarchar(100) NULL,
    PriceRaw nvarchar(100) NULL,
    CustomerIDRaw nvarchar(100) NULL,
    CountryRaw nvarchar(200) NULL,
    IngestedAtUtc datetime2(0) NOT NULL CONSTRAINT DF_RawRetail_IngestedAtUtc DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_RawRetailTransactions PRIMARY KEY CLUSTERED (RawRecordID)
);
GO

IF OBJECT_ID('etl.ETLExecutionLog', 'U') IS NULL
CREATE TABLE etl.ETLExecutionLog (
    ETLRunID uniqueidentifier NOT NULL CONSTRAINT DF_ETLExecutionLog_RunID DEFAULT NEWID(),
    PipelineName nvarchar(150) NOT NULL,
    StartTime datetime2(0) NOT NULL CONSTRAINT DF_ETLExecutionLog_StartTime DEFAULT SYSUTCDATETIME(),
    EndTime datetime2(0) NULL,
    RunStatus varchar(30) NOT NULL CONSTRAINT DF_ETLExecutionLog_Status DEFAULT 'RUNNING',
    SourceRecordCount bigint NOT NULL CONSTRAINT DF_ETLExecutionLog_SourceCount DEFAULT 0,
    LoadedRecordCount bigint NOT NULL CONSTRAINT DF_ETLExecutionLog_LoadedCount DEFAULT 0,
    RejectedRecordCount bigint NOT NULL CONSTRAINT DF_ETLExecutionLog_RejectedCount DEFAULT 0,
    ErrorMessage nvarchar(max) NULL,
    CONSTRAINT PK_ETLExecutionLog PRIMARY KEY CLUSTERED (ETLRunID),
    CONSTRAINT CK_ETLExecutionLog_Status CHECK (RunStatus IN ('RUNNING','SUCCESS','PARTIAL_SUCCESS','FAILED'))
);
GO

IF OBJECT_ID('etl.ETLSourceFiles', 'U') IS NULL
CREATE TABLE etl.ETLSourceFiles (
    SourceFileID bigint IDENTITY(1,1) NOT NULL,
    ETLRunID uniqueidentifier NOT NULL,
    FileName nvarchar(255) NOT NULL,
    FilePath nvarchar(1000) NULL,
    FileHash char(64) NULL,
    FileFormat varchar(20) NOT NULL,
    FileSizeBytes bigint NULL,
    SourceSheetCount int NULL,
    FileStatus varchar(30) NOT NULL CONSTRAINT DF_ETLSourceFiles_Status DEFAULT 'DISCOVERED',
    CreatedAt datetime2(0) NOT NULL CONSTRAINT DF_ETLSourceFiles_CreatedAt DEFAULT SYSUTCDATETIME(),
    IsTestFile bit NOT NULL CONSTRAINT DF_ETLSourceFiles_IsTest DEFAULT 0,
    CONSTRAINT PK_ETLSourceFiles PRIMARY KEY CLUSTERED (SourceFileID),
    CONSTRAINT UQ_ETLSourceFiles_FileHash UNIQUE (FileHash)
);
GO

IF OBJECT_ID('etl.ETLDataQualityResults', 'U') IS NULL
CREATE TABLE etl.ETLDataQualityResults (
    DataQualityResultID bigint IDENTITY(1,1) NOT NULL,
    ETLRunID uniqueidentifier NOT NULL,
    RuleCode varchar(20) NOT NULL,
    RuleName nvarchar(200) NOT NULL,
    RuleCategory varchar(50) NOT NULL,
    Severity varchar(20) NOT NULL,
    TotalRecords bigint NOT NULL CONSTRAINT DF_DQ_Total DEFAULT 0,
    PassedRecords bigint NOT NULL CONSTRAINT DF_DQ_Passed DEFAULT 0,
    FailedRecords bigint NOT NULL CONSTRAINT DF_DQ_Failed DEFAULT 0,
    PassRate decimal(7,4) NULL,
    FailRate decimal(7,4) NULL,
    ExecutedAt datetime2(0) NOT NULL CONSTRAINT DF_DQ_ExecutedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_ETLDataQualityResults PRIMARY KEY CLUSTERED (DataQualityResultID),
    CONSTRAINT UQ_DQResults_Run_Rule UNIQUE (ETLRunID, RuleCode),
    CONSTRAINT CK_DQResults_Counts CHECK (TotalRecords >= 0 AND PassedRecords >= 0 AND FailedRecords >= 0 AND PassedRecords + FailedRecords = TotalRecords),
    CONSTRAINT CK_DQResults_Severity CHECK (Severity IN ('ERROR','WARNING','INFO'))
);
GO

IF OBJECT_ID('etl.ETLRejectRecords', 'U') IS NULL
CREATE TABLE etl.ETLRejectRecords (
    RejectRecordID bigint IDENTITY(1,1) NOT NULL,
    ETLRunID uniqueidentifier NOT NULL,
    RawRecordID bigint NOT NULL,
    PrimaryRuleCode varchar(20) NOT NULL,
    RejectionReason nvarchar(1000) NOT NULL,
    ViolationDetails nvarchar(max) NULL,
    RejectedAt datetime2(0) NOT NULL CONSTRAINT DF_RejectRecords_RejectedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_ETLRejectRecords PRIMARY KEY CLUSTERED (RejectRecordID),
    CONSTRAINT UQ_RejectRecords_Run_Raw UNIQUE (ETLRunID, RawRecordID)
);
GO

IF OBJECT_ID('etl.ETLDuplicateRecords', 'U') IS NULL
CREATE TABLE etl.ETLDuplicateRecords (
    DuplicateRecordID bigint IDENTITY(1,1) NOT NULL,
    ETLRunID uniqueidentifier NOT NULL,
    RawRecordID bigint NOT NULL,
    KeptRawRecordID bigint NOT NULL,
    GroupRecordCount bigint NOT NULL,
    DetectedAt datetime2(0) NOT NULL CONSTRAINT DF_DuplicateRecords_DetectedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_ETLDuplicateRecords PRIMARY KEY CLUSTERED (DuplicateRecordID),
    CONSTRAINT UQ_DuplicateRecords_Run_Raw UNIQUE (ETLRunID, RawRecordID),
    CONSTRAINT CK_DuplicateRecords_Count CHECK (GroupRecordCount > 1),
    CONSTRAINT CK_DuplicateRecords_NotSelf CHECK (RawRecordID <> KeptRawRecordID)
);
GO

IF OBJECT_ID('etl.ETLBusinessExceptions', 'U') IS NULL
CREATE TABLE etl.ETLBusinessExceptions (
    BusinessExceptionID bigint IDENTITY(1,1) NOT NULL,
    ETLRunID uniqueidentifier NOT NULL,
    RawRecordID bigint NOT NULL,
    RuleCode varchar(20) NOT NULL,
    ExceptionType varchar(100) NOT NULL,
    ExceptionDescription nvarchar(1000) NOT NULL,
    DetectedAt datetime2(0) NOT NULL CONSTRAINT DF_BusinessExceptions_DetectedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_ETLBusinessExceptions PRIMARY KEY CLUSTERED (BusinessExceptionID),
    CONSTRAINT UQ_BusinessExceptions_Run_Raw_Rule UNIQUE (ETLRunID, RawRecordID, RuleCode)
);
GO

IF OBJECT_ID('dw.DimDate', 'U') IS NULL
CREATE TABLE dw.DimDate (
    DateKey int NOT NULL,
    FullDate date NOT NULL,
    [Day] tinyint NOT NULL,
    [Month] tinyint NOT NULL,
    MonthName nvarchar(20) NOT NULL,
    Quarter tinyint NOT NULL,
    [Year] smallint NOT NULL,
    WeekOfYear tinyint NOT NULL,
    DayOfWeek tinyint NOT NULL,
    DayName nvarchar(20) NOT NULL,
    IsWeekend bit NOT NULL,
    CONSTRAINT PK_DimDate PRIMARY KEY CLUSTERED (DateKey),
    CONSTRAINT UQ_DimDate_FullDate UNIQUE (FullDate)
);
GO

IF OBJECT_ID('dw.DimCustomer', 'U') IS NULL
CREATE TABLE dw.DimCustomer (
    CustomerKey int IDENTITY(1,1) NOT NULL,
    CustomerID nvarchar(100) NOT NULL,
    IsUnknown bit NOT NULL CONSTRAINT DF_DimCustomer_IsUnknown DEFAULT 0,
    CreatedAtUtc datetime2(0) NOT NULL CONSTRAINT DF_DimCustomer_CreatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_DimCustomer PRIMARY KEY CLUSTERED (CustomerKey),
    CONSTRAINT UQ_DimCustomer_CustomerID UNIQUE (CustomerID)
);
GO

IF OBJECT_ID('dw.DimCountry', 'U') IS NULL
CREATE TABLE dw.DimCountry (
    CountryKey int IDENTITY(1,1) NOT NULL,
    CountryName nvarchar(200) NOT NULL,
    CreatedAtUtc datetime2(0) NOT NULL CONSTRAINT DF_DimCountry_CreatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_DimCountry PRIMARY KEY CLUSTERED (CountryKey),
    CONSTRAINT UQ_DimCountry_CountryName UNIQUE (CountryName)
);
GO

IF OBJECT_ID('dw.DimProductService', 'U') IS NULL
CREATE TABLE dw.DimProductService (
    ProductKey int IDENTITY(1,1) NOT NULL,
    StockCode nvarchar(100) NOT NULL,
    ProductDescription nvarchar(500) NULL,
    ProductType varchar(50) NOT NULL CONSTRAINT DF_DimProduct_ProductType DEFAULT 'UNKNOWN',
    IsSpecialItem bit NOT NULL CONSTRAINT DF_DimProduct_IsSpecial DEFAULT 0,
    IsDescriptionMissing bit NOT NULL CONSTRAINT DF_DimProduct_IsDescriptionMissing DEFAULT 0,
    IsActive bit NOT NULL CONSTRAINT DF_DimProduct_IsActive DEFAULT 1,
    CreatedAtUtc datetime2(0) NOT NULL CONSTRAINT DF_DimProduct_CreatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_DimProductService PRIMARY KEY CLUSTERED (ProductKey),
    CONSTRAINT UQ_DimProductService_StockCode UNIQUE (StockCode)
);
GO

IF OBJECT_ID('dw.FactRetailTransactions', 'U') IS NULL
CREATE TABLE dw.FactRetailTransactions (
    FactTransactionKey bigint IDENTITY(1,1) NOT NULL,
    DateKey int NOT NULL,
    ProductKey int NOT NULL,
    CustomerKey int NOT NULL,
    CountryKey int NOT NULL,
    RawRecordID bigint NOT NULL,
    ETLRunID uniqueidentifier NOT NULL,
    InvoiceNumber nvarchar(100) NOT NULL,
    InvoiceDate datetime2(0) NOT NULL,
    Quantity int NOT NULL,
    UnitPrice decimal(18,4) NOT NULL,
    LineAmount AS CONVERT(decimal(18,4), Quantity) * UnitPrice PERSISTED,
    TransactionType varchar(50) NOT NULL,
    LoadedAtUtc datetime2(0) NOT NULL CONSTRAINT DF_Fact_LoadedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_FactRetailTransactions PRIMARY KEY CLUSTERED (FactTransactionKey),
    CONSTRAINT UQ_FactRetailTransactions_RawRecordID UNIQUE (RawRecordID),
    CONSTRAINT CK_FactRetail_TransactionType CHECK (TransactionType IN ('NORMAL_TRANSACTION','CANCELLATION','NEGATIVE_QUANTITY_EXCEPTION','ZERO_PRICE','BAD_DEBT_ADJUSTMENT'))
);
GO

IF NOT EXISTS (SELECT 1 FROM dw.DimCustomer WHERE CustomerKey = 0)
BEGIN
    SET IDENTITY_INSERT dw.DimCustomer ON;
    INSERT INTO dw.DimCustomer (CustomerKey, CustomerID, IsUnknown)
    VALUES (0, 'UNKNOWN', 1);
    SET IDENTITY_INSERT dw.DimCustomer OFF;
END;
GO

IF NOT EXISTS (SELECT 1 FROM dw.DimCustomer WHERE CustomerKey = 0 AND IsUnknown = 1)
    THROW 50001, 'UNKNOWN customer member is missing or invalid.', 1;
GO

IF OBJECT_ID('staging.vw_ProductionRawRetailTransactions', 'V') IS NULL
EXEC('CREATE VIEW staging.vw_ProductionRawRetailTransactions AS
SELECT r.*
FROM staging.RawRetailTransactions r
INNER JOIN etl.ETLSourceFiles sf ON r.SourceFileID = sf.SourceFileID
WHERE sf.IsTestFile = 0 AND sf.FileStatus = ''LOADED''');
GO

IF OBJECT_ID('mart.vw_ETLRunMonitoring', 'V') IS NULL
EXEC('CREATE VIEW mart.vw_ETLRunMonitoring AS
SELECT
    e.ETLRunID,
    e.PipelineName,
    e.StartTime,
    e.EndTime,
    CASE WHEN e.EndTime IS NULL THEN NULL ELSE DATEDIFF(SECOND, e.StartTime, e.EndTime) END AS DurationSeconds,
    e.RunStatus,
    e.SourceRecordCount,
    e.LoadedRecordCount,
    e.RejectedRecordCount,
    e.ErrorMessage
FROM etl.ETLExecutionLog e');
GO

IF OBJECT_ID('mart.vw_DataQualityMonitoring', 'V') IS NULL
EXEC('CREATE VIEW mart.vw_DataQualityMonitoring AS
SELECT
    dq.*,
    CASE
        WHEN dq.FailedRecords = 0 THEN ''PASS''
        WHEN dq.Severity = ''ERROR'' THEN ''CRITICAL''
        WHEN dq.Severity = ''WARNING'' THEN ''WARNING''
        ELSE ''REVIEW''
    END AS MonitoringStatus
FROM etl.ETLDataQualityResults dq');
GO

IF OBJECT_ID('mart.vw_DailySalesSummary', 'V') IS NULL
EXEC('CREATE VIEW mart.vw_DailySalesSummary AS
SELECT
    d.DateKey,
    d.FullDate,
    d.[Year],
    d.Quarter,
    d.[Month],
    d.MonthName,
    COUNT_BIG(*) AS TotalTransactions,
    SUM(CASE WHEN f.TransactionType = ''NORMAL_TRANSACTION'' THEN f.Quantity ELSE 0 END) AS NormalQuantity,
    SUM(CASE WHEN f.TransactionType = ''NORMAL_TRANSACTION'' THEN f.LineAmount ELSE 0 END) AS GrossSalesAmount
FROM dw.FactRetailTransactions f
INNER JOIN dw.DimDate d ON f.DateKey = d.DateKey
GROUP BY d.DateKey, d.FullDate, d.[Year], d.Quarter, d.[Month], d.MonthName');
GO

IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_RawRetail_SourceFile')
ALTER TABLE staging.RawRetailTransactions ADD CONSTRAINT FK_RawRetail_SourceFile FOREIGN KEY (SourceFileID) REFERENCES etl.ETLSourceFiles(SourceFileID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_RawRetail_ETLRun')
ALTER TABLE staging.RawRetailTransactions ADD CONSTRAINT FK_RawRetail_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl.ETLExecutionLog(ETLRunID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_ETLSourceFiles_ETLRun')
ALTER TABLE etl.ETLSourceFiles ADD CONSTRAINT FK_ETLSourceFiles_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl.ETLExecutionLog(ETLRunID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_DQResults_ETLRun')
ALTER TABLE etl.ETLDataQualityResults ADD CONSTRAINT FK_DQResults_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl.ETLExecutionLog(ETLRunID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_RejectRecords_ETLRun')
ALTER TABLE etl.ETLRejectRecords ADD CONSTRAINT FK_RejectRecords_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl.ETLExecutionLog(ETLRunID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_RejectRecords_RawRecord')
ALTER TABLE etl.ETLRejectRecords ADD CONSTRAINT FK_RejectRecords_RawRecord FOREIGN KEY (RawRecordID) REFERENCES staging.RawRetailTransactions(RawRecordID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_DuplicateRecords_ETLRun')
ALTER TABLE etl.ETLDuplicateRecords ADD CONSTRAINT FK_DuplicateRecords_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl.ETLExecutionLog(ETLRunID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_DuplicateRecords_Raw')
ALTER TABLE etl.ETLDuplicateRecords ADD CONSTRAINT FK_DuplicateRecords_Raw FOREIGN KEY (RawRecordID) REFERENCES staging.RawRetailTransactions(RawRecordID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_DuplicateRecords_KeptRaw')
ALTER TABLE etl.ETLDuplicateRecords ADD CONSTRAINT FK_DuplicateRecords_KeptRaw FOREIGN KEY (KeptRawRecordID) REFERENCES staging.RawRetailTransactions(RawRecordID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_BusinessExceptions_ETLRun')
ALTER TABLE etl.ETLBusinessExceptions ADD CONSTRAINT FK_BusinessExceptions_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl.ETLExecutionLog(ETLRunID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_BusinessExceptions_RawRecord')
ALTER TABLE etl.ETLBusinessExceptions ADD CONSTRAINT FK_BusinessExceptions_RawRecord FOREIGN KEY (RawRecordID) REFERENCES staging.RawRetailTransactions(RawRecordID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_FactRetail_Date')
ALTER TABLE dw.FactRetailTransactions ADD CONSTRAINT FK_FactRetail_Date FOREIGN KEY (DateKey) REFERENCES dw.DimDate(DateKey);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_FactRetail_Product')
ALTER TABLE dw.FactRetailTransactions ADD CONSTRAINT FK_FactRetail_Product FOREIGN KEY (ProductKey) REFERENCES dw.DimProductService(ProductKey);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_FactRetail_Customer')
ALTER TABLE dw.FactRetailTransactions ADD CONSTRAINT FK_FactRetail_Customer FOREIGN KEY (CustomerKey) REFERENCES dw.DimCustomer(CustomerKey);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_FactRetail_Country')
ALTER TABLE dw.FactRetailTransactions ADD CONSTRAINT FK_FactRetail_Country FOREIGN KEY (CountryKey) REFERENCES dw.DimCountry(CountryKey);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_FactRetail_ETLRun')
ALTER TABLE dw.FactRetailTransactions ADD CONSTRAINT FK_FactRetail_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl.ETLExecutionLog(ETLRunID);
GO

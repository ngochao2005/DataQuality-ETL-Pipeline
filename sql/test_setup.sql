/*
TEST setup for DataQualityDB

Creates missing TEST objects only in staging_test, etl_test, dw_test,
and mart_test. It contains no destructive statements or test data seed.

Prerequisite:
- Connect to DataQualityDB explicitly.
- Set PIPELINE_ENV=TEST only after reviewing and authorizing the script.
*/

USE [DataQualityDB];
GO

IF DB_NAME() <> N'DataQualityDB'
    THROW 50030, 'TEST setup must run in DataQualityDB only.', 1;
GO

IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'staging_test') EXEC('CREATE SCHEMA [staging_test]');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'etl_test') EXEC('CREATE SCHEMA [etl_test]');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'dw_test') EXEC('CREATE SCHEMA [dw_test]');
IF NOT EXISTS (SELECT 1 FROM sys.schemas WHERE name = 'mart_test') EXEC('CREATE SCHEMA [mart_test]');
GO

IF OBJECT_ID('staging_test.RawRetailTransactions', 'U') IS NULL
CREATE TABLE staging_test.RawRetailTransactions (
    RawRecordID bigint IDENTITY(1,1) NOT NULL,
    SourceFileID bigint NOT NULL,
    SourceFileName nvarchar(255) NULL,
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
    IngestedAtUtc datetime2(0) NOT NULL CONSTRAINT DF_RawRetailTest_IngestedAtUtc DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_RawRetailTransactionsTest PRIMARY KEY CLUSTERED (RawRecordID)
);
GO

IF OBJECT_ID('etl_test.ETLExecutionLog', 'U') IS NULL
CREATE TABLE etl_test.ETLExecutionLog (
    ETLRunID uniqueidentifier NOT NULL CONSTRAINT DF_ETLExecutionLogTest_RunID DEFAULT NEWID(),
    PipelineName nvarchar(150) NOT NULL,
    StartTime datetime2(0) NOT NULL CONSTRAINT DF_ETLExecutionLogTest_StartTime DEFAULT SYSUTCDATETIME(),
    EndTime datetime2(0) NULL,
    RunStatus varchar(30) NOT NULL CONSTRAINT DF_ETLExecutionLogTest_Status DEFAULT 'RUNNING',
    SourceRecordCount bigint NOT NULL CONSTRAINT DF_ETLExecutionLogTest_SourceCount DEFAULT 0,
    LoadedRecordCount bigint NOT NULL CONSTRAINT DF_ETLExecutionLogTest_LoadedCount DEFAULT 0,
    RejectedRecordCount bigint NOT NULL CONSTRAINT DF_ETLExecutionLogTest_RejectedCount DEFAULT 0,
    ErrorMessage nvarchar(max) NULL,
    CONSTRAINT PK_ETLExecutionLogTest PRIMARY KEY CLUSTERED (ETLRunID),
    CONSTRAINT CK_ETLExecutionLogTest_Status CHECK (RunStatus IN ('RUNNING','SUCCESS','PARTIAL_SUCCESS','FAILED'))
);
GO

IF OBJECT_ID('etl_test.ETLSourceFiles', 'U') IS NULL
CREATE TABLE etl_test.ETLSourceFiles (
    SourceFileID bigint IDENTITY(1,1) NOT NULL,
    ETLRunID uniqueidentifier NOT NULL,
    FileName nvarchar(255) NOT NULL,
    FilePath nvarchar(1000) NULL,
    FileHash char(64) NULL,
    FileFormat varchar(20) NOT NULL,
    FileSizeBytes bigint NULL,
    SourceSheetCount int NULL,
    FileStatus varchar(30) NOT NULL CONSTRAINT DF_ETLSourceFilesTest_Status DEFAULT 'DISCOVERED',
    CreatedAt datetime2(0) NOT NULL CONSTRAINT DF_ETLSourceFilesTest_CreatedAt DEFAULT SYSUTCDATETIME(),
    IsTestFile bit NOT NULL CONSTRAINT DF_ETLSourceFilesTest_IsTest DEFAULT 1,
    CONSTRAINT PK_ETLSourceFilesTest PRIMARY KEY CLUSTERED (SourceFileID),
    CONSTRAINT UQ_ETLSourceFilesTest_FileHash UNIQUE (FileHash)
);
GO

IF OBJECT_ID('etl_test.ETLDataQualityResults', 'U') IS NULL
CREATE TABLE etl_test.ETLDataQualityResults (
    DataQualityResultID bigint IDENTITY(1,1) NOT NULL,
    ETLRunID uniqueidentifier NOT NULL,
    RuleCode varchar(20) NOT NULL,
    RuleName nvarchar(200) NOT NULL,
    RuleCategory varchar(50) NOT NULL,
    Severity varchar(20) NOT NULL,
    TotalRecords bigint NOT NULL CONSTRAINT DF_DQTest_Total DEFAULT 0,
    PassedRecords bigint NOT NULL CONSTRAINT DF_DQTest_Passed DEFAULT 0,
    FailedRecords bigint NOT NULL CONSTRAINT DF_DQTest_Failed DEFAULT 0,
    PassRate decimal(7,4) NULL,
    FailRate decimal(7,4) NULL,
    ExecutedAt datetime2(0) NOT NULL CONSTRAINT DF_DQTest_ExecutedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_ETLDataQualityResultsTest PRIMARY KEY CLUSTERED (DataQualityResultID),
    CONSTRAINT UQ_DQResultsTest_Run_Rule UNIQUE (ETLRunID, RuleCode),
    CONSTRAINT CK_DQResultsTest_Counts CHECK (TotalRecords >= 0 AND PassedRecords >= 0 AND FailedRecords >= 0 AND PassedRecords + FailedRecords = TotalRecords),
    CONSTRAINT CK_DQResultsTest_Severity CHECK (Severity IN ('ERROR','WARNING','INFO'))
);
GO

IF OBJECT_ID('etl_test.ETLRejectRecords', 'U') IS NULL
CREATE TABLE etl_test.ETLRejectRecords (
    RejectRecordID bigint IDENTITY(1,1) NOT NULL,
    ETLRunID uniqueidentifier NOT NULL,
    RawRecordID bigint NOT NULL,
    PrimaryRuleCode varchar(20) NOT NULL,
    RejectionReason nvarchar(1000) NOT NULL,
    ViolationDetails nvarchar(max) NULL,
    RejectedAt datetime2(7) NOT NULL CONSTRAINT DF_RejectTest_RejectedAt DEFAULT SYSUTCDATETIME(),
    RejectStatus varchar(30) NOT NULL CONSTRAINT DF_RejectTest_Status DEFAULT 'NEW',
    ResolutionNotes nvarchar(1000) NULL,
    ResolvedAt datetime2(7) NULL,
    ReprocessedETLRunID uniqueidentifier NULL,
    CONSTRAINT PK_ETLRejectRecordsTest PRIMARY KEY CLUSTERED (RejectRecordID),
    CONSTRAINT UQ_RejectRecordsTest_Run_Raw UNIQUE (ETLRunID, RawRecordID),
    CONSTRAINT CK_RejectRecordsTest_Status CHECK (RejectStatus IN ('NEW','INVESTIGATING','READY_FOR_REPROCESS','RESOLVED','IGNORED'))
);
GO

IF OBJECT_ID('etl_test.ETLRejectCorrections', 'U') IS NULL
CREATE TABLE etl_test.ETLRejectCorrections (
    CorrectionID bigint IDENTITY(1,1) NOT NULL,
    RejectRecordID bigint NOT NULL,
    RawRecordID bigint NOT NULL,
    CorrectedInvoiceRaw nvarchar(100) NULL,
    CorrectedStockCodeRaw nvarchar(100) NULL,
    CorrectedDescriptionRaw nvarchar(500) NULL,
    CorrectedQuantityRaw nvarchar(100) NULL,
    CorrectedInvoiceDateRaw nvarchar(100) NULL,
    CorrectedPriceRaw nvarchar(100) NULL,
    CorrectedCustomerIDRaw nvarchar(100) NULL,
    CorrectedCountryRaw nvarchar(100) NULL,
    CorrectionStatus varchar(20) NOT NULL CONSTRAINT DF_CorrectionTest_Status DEFAULT 'DRAFT',
    CorrectionNotes nvarchar(1000) NOT NULL,
    CreatedBy nvarchar(128) NOT NULL CONSTRAINT DF_CorrectionTest_CreatedBy DEFAULT SUSER_SNAME(),
    CreatedAt datetime2(7) NOT NULL CONSTRAINT DF_CorrectionTest_CreatedAt DEFAULT SYSUTCDATETIME(),
    ApprovedBy nvarchar(128) NULL,
    ApprovedAt datetime2(7) NULL,
    AppliedAt datetime2(7) NULL,
    CONSTRAINT PK_ETLRejectCorrectionsTest PRIMARY KEY CLUSTERED (CorrectionID),
    CONSTRAINT CK_CorrectionTest_Status CHECK (CorrectionStatus IN ('DRAFT','APPROVED','APPLIED','CANCELLED')),
    CONSTRAINT CK_CorrectionTest_Values CHECK (
        CorrectedInvoiceRaw IS NOT NULL OR CorrectedStockCodeRaw IS NOT NULL OR
        CorrectedDescriptionRaw IS NOT NULL OR CorrectedQuantityRaw IS NOT NULL OR
        CorrectedInvoiceDateRaw IS NOT NULL OR CorrectedPriceRaw IS NOT NULL OR
        CorrectedCustomerIDRaw IS NOT NULL OR CorrectedCountryRaw IS NOT NULL
    )
);
GO

IF OBJECT_ID('etl_test.ETLDuplicateRecords', 'U') IS NULL
CREATE TABLE etl_test.ETLDuplicateRecords (
    DuplicateRecordID bigint IDENTITY(1,1) NOT NULL,
    ETLRunID uniqueidentifier NOT NULL,
    RawRecordID bigint NOT NULL,
    KeptRawRecordID bigint NOT NULL,
    GroupRecordCount bigint NOT NULL,
    DetectedAt datetime2(6) NOT NULL CONSTRAINT DF_DuplicateTest_DetectedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_ETLDuplicateRecordsTest PRIMARY KEY CLUSTERED (DuplicateRecordID),
    CONSTRAINT UQ_DuplicateRecordsTest_Run_Raw UNIQUE (ETLRunID, RawRecordID),
    CONSTRAINT CK_DuplicateRecordsTest_Count CHECK (GroupRecordCount > 1),
    CONSTRAINT CK_DuplicateRecordsTest_NotSelf CHECK (RawRecordID <> KeptRawRecordID)
);
GO

IF OBJECT_ID('etl_test.ETLBusinessExceptions', 'U') IS NULL
CREATE TABLE etl_test.ETLBusinessExceptions (
    BusinessExceptionID bigint IDENTITY(1,1) NOT NULL,
    ETLRunID uniqueidentifier NOT NULL,
    RawRecordID bigint NOT NULL,
    RuleCode varchar(20) NOT NULL,
    ExceptionType varchar(100) NOT NULL,
    ExceptionDescription nvarchar(2000) NOT NULL,
    DetectedAt datetime2(6) NOT NULL CONSTRAINT DF_BusinessExceptionsTest_DetectedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_ETLBusinessExceptionsTest PRIMARY KEY CLUSTERED (BusinessExceptionID),
    CONSTRAINT UQ_BusinessExceptionsTest_Run_Raw_Rule UNIQUE (ETLRunID, RawRecordID, RuleCode)
);
GO

IF OBJECT_ID('dw_test.DimDate', 'U') IS NULL
CREATE TABLE dw_test.DimDate (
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
    CONSTRAINT PK_DimDateTest PRIMARY KEY CLUSTERED (DateKey),
    CONSTRAINT UQ_DimDateTest_FullDate UNIQUE (FullDate)
);
GO

IF OBJECT_ID('dw_test.DimCustomer', 'U') IS NULL
CREATE TABLE dw_test.DimCustomer (
    CustomerKey int IDENTITY(1,1) NOT NULL,
    CustomerID nvarchar(100) NOT NULL,
    IsUnknown bit NOT NULL CONSTRAINT DF_DimCustomerTest_IsUnknown DEFAULT 0,
    CreatedAtUtc datetime2(0) NOT NULL CONSTRAINT DF_DimCustomerTest_CreatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_DimCustomerTest PRIMARY KEY CLUSTERED (CustomerKey),
    CONSTRAINT UQ_DimCustomerTest_CustomerID UNIQUE (CustomerID)
);
GO

IF OBJECT_ID('dw_test.DimCountry', 'U') IS NULL
CREATE TABLE dw_test.DimCountry (
    CountryKey int IDENTITY(1,1) NOT NULL,
    CountryName nvarchar(200) NOT NULL,
    CreatedAtUtc datetime2(0) NOT NULL CONSTRAINT DF_DimCountryTest_CreatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_DimCountryTest PRIMARY KEY CLUSTERED (CountryKey),
    CONSTRAINT UQ_DimCountryTest_CountryName UNIQUE (CountryName)
);
GO

IF OBJECT_ID('dw_test.DimProductService', 'U') IS NULL
CREATE TABLE dw_test.DimProductService (
    ProductKey int IDENTITY(1,1) NOT NULL,
    StockCode nvarchar(100) NOT NULL,
    ProductDescription nvarchar(500) NULL,
    ProductType varchar(50) NOT NULL CONSTRAINT DF_DimProductTest_ProductType DEFAULT 'UNKNOWN',
    IsSpecialItem bit NOT NULL CONSTRAINT DF_DimProductTest_IsSpecial DEFAULT 0,
    IsDescriptionMissing bit NOT NULL CONSTRAINT DF_DimProductTest_IsDescriptionMissing DEFAULT 0,
    IsActive bit NOT NULL CONSTRAINT DF_DimProductTest_IsActive DEFAULT 1,
    CreatedAtUtc datetime2(0) NOT NULL CONSTRAINT DF_DimProductTest_CreatedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_DimProductServiceTest PRIMARY KEY CLUSTERED (ProductKey),
    CONSTRAINT UQ_DimProductServiceTest_StockCode UNIQUE (StockCode)
);
GO

IF OBJECT_ID('dw_test.FactRetailTransactions', 'U') IS NULL
CREATE TABLE dw_test.FactRetailTransactions (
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
    LoadedAtUtc datetime2(0) NOT NULL CONSTRAINT DF_FactTest_LoadedAt DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_FactRetailTransactionsTest PRIMARY KEY CLUSTERED (FactTransactionKey),
    CONSTRAINT UQ_FactRetailTransactionsTest_RawRecordID UNIQUE (RawRecordID),
    CONSTRAINT CK_FactRetailTest_TransactionType CHECK (TransactionType IN ('NORMAL_TRANSACTION','CANCELLATION','NEGATIVE_QUANTITY_EXCEPTION','ZERO_PRICE','BAD_DEBT_ADJUSTMENT'))
);
GO

-- Ensure the TEST Fact allowlist exists even when the table predates this setup.
-- Validate existing values first; never rewrite or delete data as setup cleanup.
IF OBJECT_ID('dw_test.FactRetailTransactions', 'U') IS NULL
    THROW 50021, 'TEST Fact table is unavailable; TransactionType constraint was not installed.', 1;

IF EXISTS (
    SELECT 1
    FROM dw_test.FactRetailTransactions
    WHERE TransactionType IS NULL
       OR TransactionType NOT IN
          ('NORMAL_TRANSACTION','CANCELLATION','NEGATIVE_QUANTITY_EXCEPTION','ZERO_PRICE','BAD_DEBT_ADJUSTMENT')
)
    THROW 50022, 'TEST Fact contains a TransactionType outside the approved allowlist; no data was changed.', 1;

IF EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID('dw_test.FactRetailTransactions')
      AND name = 'CK_FactRetailTest_TransactionType'
      AND (is_disabled = 1 OR is_not_trusted = 1)
)
    THROW 50023, 'The TEST Fact TransactionType CHECK exists but is disabled or untrusted.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID('dw_test.FactRetailTransactions')
      AND name = 'CK_FactRetailTest_TransactionType'
)
BEGIN
    ALTER TABLE dw_test.FactRetailTransactions WITH CHECK
    ADD CONSTRAINT CK_FactRetailTest_TransactionType
        CHECK (TransactionType IN ('NORMAL_TRANSACTION','CANCELLATION','NEGATIVE_QUANTITY_EXCEPTION','ZERO_PRICE','BAD_DEBT_ADJUSTMENT'));
END;
GO

IF NOT EXISTS (SELECT 1 FROM dw_test.DimCustomer WHERE CustomerKey = 0)
BEGIN
    SET IDENTITY_INSERT dw_test.DimCustomer ON;
    INSERT INTO dw_test.DimCustomer (CustomerKey, CustomerID, IsUnknown)
    VALUES (0, 'UNKNOWN', 1);
    SET IDENTITY_INSERT dw_test.DimCustomer OFF;
END;
GO

IF EXISTS (
    SELECT 1
    FROM dw_test.DimCustomer
    WHERE CustomerKey = 0
      AND (IsUnknown <> 1 OR CustomerID <> 'UNKNOWN')
)
    THROW 50001, 'UNKNOWN customer member key 0 is inconsistent.', 1;

IF (SELECT COUNT(*) FROM dw_test.DimCustomer WHERE CustomerKey = 0 AND IsUnknown = 1) <> 1
    THROW 50002, 'UNKNOWN customer member must exist exactly once.', 1;
GO

IF OBJECT_ID('staging_test.vw_TestRawRetailTransactions', 'V') IS NULL
EXEC('CREATE VIEW staging_test.vw_TestRawRetailTransactions AS
SELECT r.* FROM staging_test.RawRetailTransactions r
INNER JOIN etl_test.ETLSourceFiles sf ON r.SourceFileID = sf.SourceFileID
WHERE sf.IsTestFile = 1 OR sf.FileStatus = ''LOADED''');
GO

IF OBJECT_ID('mart_test.vw_ETLRunMonitoring', 'V') IS NULL
EXEC('CREATE VIEW mart_test.vw_ETLRunMonitoring AS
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
FROM etl_test.ETLExecutionLog e');
GO

IF OBJECT_ID('mart_test.vw_DataQualityMonitoring', 'V') IS NULL
EXEC('CREATE VIEW mart_test.vw_DataQualityMonitoring AS
SELECT
    dq.*,
    CASE
        WHEN dq.FailedRecords = 0 THEN ''PASS''
        WHEN dq.Severity = ''ERROR'' THEN ''CRITICAL''
        WHEN dq.Severity = ''WARNING'' THEN ''WARNING''
        ELSE ''REVIEW''
    END AS MonitoringStatus
FROM etl_test.ETLDataQualityResults dq');
GO

IF OBJECT_ID('mart_test.vw_DailySalesSummary', 'V') IS NULL
EXEC('CREATE VIEW mart_test.vw_DailySalesSummary AS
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
FROM dw_test.FactRetailTransactions f
INNER JOIN dw_test.DimDate d ON f.DateKey = d.DateKey
GROUP BY d.DateKey, d.FullDate, d.[Year], d.Quarter, d.[Month], d.MonthName');
GO

IF OBJECT_ID('mart_test.vw_ProductSalesSummary', 'V') IS NULL
EXEC('CREATE VIEW mart_test.vw_ProductSalesSummary AS
SELECT
    p.ProductKey,
    p.StockCode,
    p.ProductDescription,
    p.ProductType,
    p.IsSpecialItem,
    COUNT_BIG(*) AS TotalTransactionLines,
    SUM(CASE WHEN f.TransactionType = ''NORMAL_TRANSACTION'' THEN f.Quantity ELSE 0 END) AS TotalQuantitySold,
    SUM(CASE WHEN f.TransactionType = ''NORMAL_TRANSACTION'' THEN f.LineAmount ELSE 0 END) AS GrossSalesAmount
FROM dw_test.FactRetailTransactions f
INNER JOIN dw_test.DimProductService p ON f.ProductKey = p.ProductKey
GROUP BY p.ProductKey, p.StockCode, p.ProductDescription, p.ProductType, p.IsSpecialItem');
GO

IF OBJECT_ID('mart_test.vw_CountrySalesSummary', 'V') IS NULL
EXEC('CREATE VIEW mart_test.vw_CountrySalesSummary AS
SELECT
    c.CountryKey,
    c.CountryName,
    COUNT_BIG(*) AS TotalTransactionLines,
    SUM(CASE WHEN f.TransactionType = ''NORMAL_TRANSACTION'' THEN f.Quantity ELSE 0 END) AS TotalQuantitySold,
    SUM(CASE WHEN f.TransactionType = ''NORMAL_TRANSACTION'' THEN f.LineAmount ELSE 0 END) AS GrossSalesAmount
FROM dw_test.FactRetailTransactions f
INNER JOIN dw_test.DimCountry c ON f.CountryKey = c.CountryKey
GROUP BY c.CountryKey, c.CountryName');
GO

IF OBJECT_ID('mart_test.vw_DataQualitySummary', 'V') IS NULL
EXEC('CREATE VIEW mart_test.vw_DataQualitySummary AS
SELECT
    dq.ETLRunID,
    COUNT(*) AS TotalRulesExecuted,
    SUM(dq.FailedRecords) AS TotalRuleViolations,
    SUM(CASE WHEN dq.Severity = ''ERROR'' THEN dq.FailedRecords ELSE 0 END) AS ErrorViolations,
    SUM(CASE WHEN dq.Severity = ''WARNING'' THEN dq.FailedRecords ELSE 0 END) AS WarningViolations,
    AVG(CAST(dq.PassRate AS decimal(10,4))) AS AveragePassRate
FROM etl_test.ETLDataQualityResults dq
GROUP BY dq.ETLRunID');
GO

IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_RawRetailTest_SourceFile')
ALTER TABLE staging_test.RawRetailTransactions ADD CONSTRAINT FK_RawRetailTest_SourceFile FOREIGN KEY (SourceFileID) REFERENCES etl_test.ETLSourceFiles(SourceFileID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_RawRetailTest_ETLRun')
ALTER TABLE staging_test.RawRetailTransactions ADD CONSTRAINT FK_RawRetailTest_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl_test.ETLExecutionLog(ETLRunID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_ETLSourceFilesTest_ETLRun')
ALTER TABLE etl_test.ETLSourceFiles ADD CONSTRAINT FK_ETLSourceFilesTest_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl_test.ETLExecutionLog(ETLRunID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_DQResultsTest_ETLRun')
ALTER TABLE etl_test.ETLDataQualityResults ADD CONSTRAINT FK_DQResultsTest_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl_test.ETLExecutionLog(ETLRunID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_RejectRecordsTest_ETLRun')
ALTER TABLE etl_test.ETLRejectRecords ADD CONSTRAINT FK_RejectRecordsTest_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl_test.ETLExecutionLog(ETLRunID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_RejectRecordsTest_Raw')
ALTER TABLE etl_test.ETLRejectRecords ADD CONSTRAINT FK_RejectRecordsTest_Raw FOREIGN KEY (RawRecordID) REFERENCES staging_test.RawRetailTransactions(RawRecordID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_CorrectionTest_Reject')
ALTER TABLE etl_test.ETLRejectCorrections ADD CONSTRAINT FK_CorrectionTest_Reject FOREIGN KEY (RejectRecordID) REFERENCES etl_test.ETLRejectRecords(RejectRecordID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_CorrectionTest_Raw')
ALTER TABLE etl_test.ETLRejectCorrections ADD CONSTRAINT FK_CorrectionTest_Raw FOREIGN KEY (RawRecordID) REFERENCES staging_test.RawRetailTransactions(RawRecordID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_DuplicateRecordsTest_ETLRun')
ALTER TABLE etl_test.ETLDuplicateRecords ADD CONSTRAINT FK_DuplicateRecordsTest_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl_test.ETLExecutionLog(ETLRunID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_DuplicateRecordsTest_Raw')
ALTER TABLE etl_test.ETLDuplicateRecords ADD CONSTRAINT FK_DuplicateRecordsTest_Raw FOREIGN KEY (RawRecordID) REFERENCES staging_test.RawRetailTransactions(RawRecordID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_DuplicateRecordsTest_KeptRaw')
ALTER TABLE etl_test.ETLDuplicateRecords ADD CONSTRAINT FK_DuplicateRecordsTest_KeptRaw FOREIGN KEY (KeptRawRecordID) REFERENCES staging_test.RawRetailTransactions(RawRecordID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_BusinessExceptionsTest_ETLRun')
ALTER TABLE etl_test.ETLBusinessExceptions ADD CONSTRAINT FK_BusinessExceptionsTest_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl_test.ETLExecutionLog(ETLRunID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_BusinessExceptionsTest_Raw')
ALTER TABLE etl_test.ETLBusinessExceptions ADD CONSTRAINT FK_BusinessExceptionsTest_Raw FOREIGN KEY (RawRecordID) REFERENCES staging_test.RawRetailTransactions(RawRecordID);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_FactRetailTest_Date')
ALTER TABLE dw_test.FactRetailTransactions ADD CONSTRAINT FK_FactRetailTest_Date FOREIGN KEY (DateKey) REFERENCES dw_test.DimDate(DateKey);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_FactRetailTest_Product')
ALTER TABLE dw_test.FactRetailTransactions ADD CONSTRAINT FK_FactRetailTest_Product FOREIGN KEY (ProductKey) REFERENCES dw_test.DimProductService(ProductKey);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_FactRetailTest_Customer')
ALTER TABLE dw_test.FactRetailTransactions ADD CONSTRAINT FK_FactRetailTest_Customer FOREIGN KEY (CustomerKey) REFERENCES dw_test.DimCustomer(CustomerKey);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_FactRetailTest_Country')
ALTER TABLE dw_test.FactRetailTransactions ADD CONSTRAINT FK_FactRetailTest_Country FOREIGN KEY (CountryKey) REFERENCES dw_test.DimCountry(CountryKey);
IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_FactRetailTest_ETLRun')
ALTER TABLE dw_test.FactRetailTransactions ADD CONSTRAINT FK_FactRetailTest_ETLRun FOREIGN KEY (ETLRunID) REFERENCES etl_test.ETLExecutionLog(ETLRunID);
GO

IF NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = 'FK_ETLTestRejectRecords_ReprocessedRun')
ALTER TABLE etl_test.ETLRejectRecords ADD CONSTRAINT FK_ETLTestRejectRecords_ReprocessedRun FOREIGN KEY (ReprocessedETLRunID) REFERENCES etl_test.ETLExecutionLog(ETLRunID);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_RawRetailTransactions_Test_ETLRunID' AND object_id = OBJECT_ID('staging_test.RawRetailTransactions'))
CREATE NONCLUSTERED INDEX IX_RawRetailTransactions_Test_ETLRunID ON staging_test.RawRetailTransactions(ETLRunID);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_RawRetailTransactions_Test_SourceFileID' AND object_id = OBJECT_ID('staging_test.RawRetailTransactions'))
CREATE NONCLUSTERED INDEX IX_RawRetailTransactions_Test_SourceFileID ON staging_test.RawRetailTransactions(SourceFileID);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_ETLTestRejectRecords_ETLRunID' AND object_id = OBJECT_ID('etl_test.ETLRejectRecords'))
CREATE NONCLUSTERED INDEX IX_ETLTestRejectRecords_ETLRunID ON etl_test.ETLRejectRecords(ETLRunID);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_ETLTestRejectRecords_RawRecordID' AND object_id = OBJECT_ID('etl_test.ETLRejectRecords'))
CREATE NONCLUSTERED INDEX IX_ETLTestRejectRecords_RawRecordID ON etl_test.ETLRejectRecords(RawRecordID);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_ETLTestRejectCorrections_RawRecordID' AND object_id = OBJECT_ID('etl_test.ETLRejectCorrections'))
CREATE NONCLUSTERED INDEX IX_ETLTestRejectCorrections_RawRecordID ON etl_test.ETLRejectCorrections(RawRecordID);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_DQResults_Test_ETLRunID' AND object_id = OBJECT_ID('etl_test.ETLDataQualityResults'))
CREATE NONCLUSTERED INDEX IX_DQResults_Test_ETLRunID ON etl_test.ETLDataQualityResults(ETLRunID);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_DuplicateRecords_Test_ETLRunID' AND object_id = OBJECT_ID('etl_test.ETLDuplicateRecords'))
CREATE NONCLUSTERED INDEX IX_DuplicateRecords_Test_ETLRunID ON etl_test.ETLDuplicateRecords(ETLRunID);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_BusinessExceptions_Test_ETLRunID' AND object_id = OBJECT_ID('etl_test.ETLBusinessExceptions'))
CREATE NONCLUSTERED INDEX IX_BusinessExceptions_Test_ETLRunID ON etl_test.ETLBusinessExceptions(ETLRunID);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_TestFact_DateKey' AND object_id = OBJECT_ID('dw_test.FactRetailTransactions'))
CREATE NONCLUSTERED INDEX IX_TestFact_DateKey ON dw_test.FactRetailTransactions(DateKey);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_TestFact_ProductKey' AND object_id = OBJECT_ID('dw_test.FactRetailTransactions'))
CREATE NONCLUSTERED INDEX IX_TestFact_ProductKey ON dw_test.FactRetailTransactions(ProductKey);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_TestFact_CustomerKey' AND object_id = OBJECT_ID('dw_test.FactRetailTransactions'))
CREATE NONCLUSTERED INDEX IX_TestFact_CustomerKey ON dw_test.FactRetailTransactions(CustomerKey);

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_TestFact_CountryKey' AND object_id = OBJECT_ID('dw_test.FactRetailTransactions'))
CREATE NONCLUSTERED INDEX IX_TestFact_CountryKey ON dw_test.FactRetailTransactions(CountryKey);
GO

IF EXISTS (
    SELECT 1
    FROM (VALUES
        ('staging_test.RawRetailTransactions','RawRecordID'),('staging_test.RawRetailTransactions','SourceFileID'),
        ('staging_test.RawRetailTransactions','ETLRunID'),('staging_test.RawRetailTransactions','SourceSheet'),
        ('staging_test.RawRetailTransactions','SourceRowNumber'),('staging_test.RawRetailTransactions','InvoiceRaw'),
        ('staging_test.RawRetailTransactions','StockCodeRaw'),('staging_test.RawRetailTransactions','DescriptionRaw'),
        ('staging_test.RawRetailTransactions','QuantityRaw'),('staging_test.RawRetailTransactions','InvoiceDateRaw'),
        ('staging_test.RawRetailTransactions','PriceRaw'),('staging_test.RawRetailTransactions','CustomerIDRaw'),
        ('staging_test.RawRetailTransactions','CountryRaw'),
        ('etl_test.ETLExecutionLog','ETLRunID'),('etl_test.ETLExecutionLog','RunStatus'),
        ('etl_test.ETLSourceFiles','SourceFileID'),('etl_test.ETLSourceFiles','FileHash'),
        ('etl_test.ETLRejectRecords','RejectRecordID'),('etl_test.ETLRejectRecords','RejectStatus'),
        ('etl_test.ETLRejectRecords','ReprocessedETLRunID'),
        ('etl_test.ETLRejectCorrections','CorrectionID'),('etl_test.ETLRejectCorrections','RejectRecordID'),
        ('etl_test.ETLRejectCorrections','RawRecordID'),('etl_test.ETLRejectCorrections','CorrectionStatus'),
        ('dw_test.FactRetailTransactions','FactTransactionKey'),('dw_test.FactRetailTransactions','DateKey'),
        ('dw_test.FactRetailTransactions','ProductKey'),('dw_test.FactRetailTransactions','CustomerKey'),
        ('dw_test.FactRetailTransactions','CountryKey'),('dw_test.FactRetailTransactions','RawRecordID'),
        ('dw_test.FactRetailTransactions','ETLRunID'),('dw_test.FactRetailTransactions','InvoiceNumber'),
        ('dw_test.FactRetailTransactions','InvoiceDate'),('dw_test.FactRetailTransactions','Quantity'),
        ('dw_test.FactRetailTransactions','UnitPrice'),('dw_test.FactRetailTransactions','LineAmount'),
        ('dw_test.FactRetailTransactions','TransactionType')
    ) AS required(object_name,column_name)
    LEFT JOIN sys.columns c ON c.object_id = OBJECT_ID(required.object_name)
        AND c.name = required.column_name
    WHERE c.column_id IS NULL
)
THROW 50020, 'TEST setup compatibility check failed: a required table or column is missing.', 1;
GO

IF EXISTS (
    SELECT 1
    FROM sys.columns c
    WHERE c.object_id IN (
        OBJECT_ID('staging_test.RawRetailTransactions'),
        OBJECT_ID('dw_test.FactRetailTransactions')
    )
      AND (
          (c.name = 'RawRecordID' AND c.system_type_id <> TYPE_ID('bigint'))
          OR (c.name = 'ETLRunID' AND c.system_type_id <> TYPE_ID('uniqueidentifier'))
          OR (c.name = 'DateKey' AND c.system_type_id <> TYPE_ID('int'))
          OR (c.name = 'ProductKey' AND c.system_type_id <> TYPE_ID('int'))
          OR (c.name = 'CustomerKey' AND c.system_type_id <> TYPE_ID('int'))
          OR (c.name = 'CountryKey' AND c.system_type_id <> TYPE_ID('int'))
          OR (c.name = 'Quantity' AND c.system_type_id <> TYPE_ID('int'))
          OR (c.name = 'UnitPrice' AND c.system_type_id <> TYPE_ID('decimal'))
      )
)
THROW 50021, 'TEST setup compatibility check failed: a required key or fact column has an incompatible type.', 1;
GO

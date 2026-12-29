USE [DataQualityDB];
GO

IF DB_NAME() <> N'DataQualityDB'
    THROW 50020, 'Migration stopped: current database is not DataQualityDB.', 1;
GO

SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF OBJECT_ID(N'dw_test.FactRetailTransactions', N'U') IS NULL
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
    WHERE parent_object_id = OBJECT_ID(N'dw_test.FactRetailTransactions')
      AND name = N'CK_FactRetailTest_TransactionType'
      AND (is_disabled = 1 OR is_not_trusted = 1)
)
    THROW 50023, 'The TEST Fact TransactionType CHECK exists but is disabled or untrusted.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID(N'dw_test.FactRetailTransactions')
      AND name = N'CK_FactRetailTest_TransactionType'
)
BEGIN
    ALTER TABLE dw_test.FactRetailTransactions WITH CHECK
    ADD CONSTRAINT CK_FactRetailTest_TransactionType
        CHECK (TransactionType IN ('NORMAL_TRANSACTION','CANCELLATION','NEGATIVE_QUANTITY_EXCEPTION','ZERO_PRICE','BAD_DEBT_ADJUSTMENT'));
END;

COMMIT TRANSACTION;
GO

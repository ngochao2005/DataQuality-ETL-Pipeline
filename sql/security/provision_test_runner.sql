/*
    DBA-reviewed mapping and object-grant phase for the TEST SQL login.

    This file deliberately contains no password and does not create a server
    login. A DBA must create [etl_test_runner] in master through the approved
    secret-handling process, then review and run this file separately.

    The server guard is pinned to the TEST instance previously identified for
    this project. Change it only after independently confirming the intended
    TEST instance. Do not run this script on another SQL Server.
*/

USE [master];
GO

/* Clear only this script's stale session-local marker before the checks. */
IF OBJECT_ID(N'tempdb..#etl_test_runner_server_preflight') IS NOT NULL
    DROP TABLE #etl_test_runner_server_preflight;

DECLARE @ExpectedTestServerName sysname = N'DESKTOP-IMDB0IM\SQLEXPRESS';

IF DB_NAME() <> N'master'
    THROW 51000, 'Login preflight must run in master.', 1;

IF CONVERT(sysname, SERVERPROPERTY('ServerName')) <> @ExpectedTestServerName
    THROW 51001, 'SQL Server instance does not match the approved TEST instance.', 1;

IF ISNULL(CONVERT(int, SERVERPROPERTY('IsIntegratedSecurityOnly')), 1) <> 0
    THROW 51006, 'SQL Server must already support SQL authentication; do not change server mode in this script.', 1;

DECLARE @LoginId int = SUSER_ID(N'etl_test_runner');

IF @LoginId IS NULL
    THROW 51002, 'Create the TEST SQL login through the approved DBA secret workflow first.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM sys.server_principals
    WHERE principal_id = @LoginId
      AND type_desc = N'SQL_LOGIN'
      AND is_disabled = 0
)
    THROW 51003, 'TEST login is missing, disabled, or is not a SQL login.', 1;

IF EXISTS (
    SELECT 1
    FROM sys.server_role_members
    WHERE member_principal_id = @LoginId
)
    THROW 51004, 'TEST login has server-role membership; stop for DBA review.', 1;

IF EXISTS (
    SELECT 1
    FROM sys.server_principals AS owned_server_principal
    WHERE owned_server_principal.owning_principal_id = @LoginId
)
    THROW 51008, 'TEST login owns one or more server principals; stop for DBA review.', 1;

IF EXISTS (
    SELECT 1
    FROM sys.server_permissions
    WHERE grantee_principal_id = @LoginId
      AND NOT (
          class = 100
          AND major_id = 0
          AND minor_id = 0
          AND permission_name = N'CONNECT SQL'
          AND state = 'G'
      )
)
    THROW 51005, 'TEST login has an unapproved direct server permission or state; stop for DBA review.', 1;

IF EXISTS (
    SELECT 1
    FROM sys.server_permissions AS public_permission
    JOIN sys.server_principals AS public_principal
      ON public_principal.principal_id = public_permission.grantee_principal_id
    WHERE public_principal.name = N'public'
      AND NOT (
          (
              public_permission.class = 100
              AND public_permission.major_id = 0
              AND public_permission.minor_id = 0
              AND public_permission.permission_name = N'CONNECT SQL'
              AND public_permission.state = 'G'
          )
          OR (
              public_permission.class = 100
              AND public_permission.major_id = 0
              AND public_permission.minor_id = 0
              AND public_permission.permission_name = N'VIEW ANY DATABASE'
              AND public_permission.state = 'G'
          )
          OR (
              public_permission.class = 105
              AND public_permission.minor_id = 0
              AND public_permission.permission_name = N'CONNECT'
              AND public_permission.state = 'G'
              AND EXISTS (
                  SELECT 1
                  FROM sys.endpoints AS endpoint_metadata
                  JOIN (VALUES
                      (N'TSQL Local Machine', N'SHARED_MEMORY'),
                      (N'TSQL Named Pipes', N'NAMED_PIPES'),
                      (N'TSQL Default TCP', N'TCP'),
                      (N'TSQL Default VIA', N'VIA')
                  ) AS approved_endpoint(endpoint_name, protocol_desc)
                    ON approved_endpoint.endpoint_name COLLATE DATABASE_DEFAULT
                     = endpoint_metadata.name COLLATE DATABASE_DEFAULT
                   AND approved_endpoint.protocol_desc COLLATE DATABASE_DEFAULT
                     = endpoint_metadata.protocol_desc COLLATE DATABASE_DEFAULT
                  WHERE endpoint_metadata.endpoint_id = public_permission.major_id
                    AND endpoint_metadata.type_desc = N'TSQL'
                    AND endpoint_metadata.is_admin_endpoint = 0
                    AND endpoint_metadata.state_desc = N'STARTED'
              )
          )
      )
)
    THROW 51007, 'Server public role has an unapproved direct permission, state, or endpoint; stop for DBA review.', 1;

/* The local temp table proves the following batch shares this successful preflight session. */
CREATE TABLE #etl_test_runner_server_preflight (
    session_id int NOT NULL,
    marker uniqueidentifier NOT NULL
);

INSERT INTO #etl_test_runner_server_preflight (session_id, marker)
VALUES (@@SPID, '6B7467BA-0F24-4C20-98D2-76610D09AF5A');
GO

USE [DataQualityDB];
GO

IF OBJECT_ID(N'tempdb..#etl_test_runner_server_preflight') IS NULL
    THROW 51009, 'Server preflight marker is missing; run the complete script in one session.', 1;

IF NOT EXISTS (
    SELECT 1
    FROM #etl_test_runner_server_preflight
    WHERE session_id = @@SPID
      AND marker = '6B7467BA-0F24-4C20-98D2-76610D09AF5A'
)
    THROW 51009, 'Server preflight marker does not match this session; run the complete script in one session.', 1;

DROP TABLE #etl_test_runner_server_preflight;

SET XACT_ABORT ON;

DECLARE @ExpectedTestServerName sysname = N'DESKTOP-IMDB0IM\SQLEXPRESS';
DECLARE @LoginSid varbinary(85) = SUSER_SID(N'etl_test_runner');
DECLARE @UserId int = DATABASE_PRINCIPAL_ID(N'etl_test_runner');

IF DB_NAME() <> N'DataQualityDB'
    THROW 51010, 'Provisioning target must be DataQualityDB.', 1;

IF CONVERT(sysname, SERVERPROPERTY('ServerName')) <> @ExpectedTestServerName
    THROW 51011, 'SQL Server instance does not match the approved TEST instance.', 1;

IF @LoginSid IS NULL
    THROW 51012, 'TEST SQL login does not exist on this instance.', 1;

IF OBJECT_ID(N'staging_test.RawRetailTransactions', N'U') IS NULL
   OR OBJECT_ID(N'staging_test.vw_TestRawRetailTransactions', N'V') IS NULL
   OR OBJECT_ID(N'etl_test.ETLExecutionLog', N'U') IS NULL
   OR OBJECT_ID(N'etl_test.ETLSourceFiles', N'U') IS NULL
   OR OBJECT_ID(N'etl_test.ETLDataQualityResults', N'U') IS NULL
   OR OBJECT_ID(N'etl_test.ETLDuplicateRecords', N'U') IS NULL
   OR OBJECT_ID(N'etl_test.ETLRejectRecords', N'U') IS NULL
   OR OBJECT_ID(N'etl_test.ETLRejectCorrections', N'U') IS NULL
   OR OBJECT_ID(N'etl_test.ETLBusinessExceptions', N'U') IS NULL
   OR OBJECT_ID(N'dw_test.DimDate', N'U') IS NULL
   OR OBJECT_ID(N'dw_test.DimCountry', N'U') IS NULL
   OR OBJECT_ID(N'dw_test.DimCustomer', N'U') IS NULL
   OR OBJECT_ID(N'dw_test.DimProductService', N'U') IS NULL
   OR OBJECT_ID(N'dw_test.FactRetailTransactions', N'U') IS NULL
   OR OBJECT_ID(N'mart_test.vw_ETLRunMonitoring', N'V') IS NULL
   OR OBJECT_ID(N'mart_test.vw_DataQualityMonitoring', N'V') IS NULL
   OR OBJECT_ID(N'mart_test.vw_DataQualitySummary', N'V') IS NULL
   OR OBJECT_ID(N'mart_test.vw_DailySalesSummary', N'V') IS NULL
   OR OBJECT_ID(N'mart_test.vw_ProductSalesSummary', N'V') IS NULL
   OR OBJECT_ID(N'mart_test.vw_CountrySalesSummary', N'V') IS NULL
    THROW 51013, 'One or more required TEST objects are missing.', 1;

IF @UserId IS NOT NULL
   AND NOT EXISTS (
       SELECT 1
       FROM sys.database_principals
       WHERE principal_id = @UserId
         AND sid = @LoginSid
         AND type_desc = N'SQL_USER'
   )
    THROW 51014, 'Existing database user is not correctly mapped to the TEST login.', 1;

IF @UserId IS NOT NULL AND EXISTS (
    SELECT 1
    FROM sys.database_principals
    WHERE principal_id = @UserId
      AND ISNULL(default_schema_name, N'') <> N'etl_test'
)
    THROW 51023, 'Existing TEST user default schema is not etl_test; stop for DBA review.', 1;

IF @UserId IS NOT NULL AND EXISTS (
    SELECT 1
    FROM sys.database_role_members
    WHERE member_principal_id = @UserId
)
    THROW 51015, 'Existing TEST user has database-role membership; stop for DBA review.', 1;

IF @UserId IS NOT NULL AND EXISTS (
    SELECT 1
    FROM sys.database_principals AS owned_database_principal
    WHERE owned_database_principal.owning_principal_id = @UserId
)
    THROW 51022, 'TEST user owns one or more database principals; stop for DBA review.', 1;

/*
    Class-1 object permissions are checked against the object/action allowlist
    below. All other direct permission classes must be the exact database
    CONNECT GRANT row; schema and other securables fail closed.
*/
IF @UserId IS NOT NULL AND EXISTS (
    SELECT 1
    FROM sys.database_permissions
    WHERE grantee_principal_id = @UserId
      AND class <> 1
      AND NOT (
          class = 0
          AND major_id = 0
          AND minor_id = 0
          AND permission_name = N'CONNECT'
          AND state = 'G'
      )
)
    THROW 51016, 'Existing direct permission on a non-object securable is not approved.', 1;

/*
    public is an implicit database role membership. Do not change its grants.
    Permit the exact database metadata grants below and object-level SELECT
    GRANT rows only when major_id resolves in sys.all_objects (in schema sys)
    OR via OBJECT_SCHEMA_NAME/OBJECT_NAME/OBJECTPROPERTYEX (schema sys,
    IsMSShipped = 1, IsView = 1) to an explicitly allowlisted system object
    name.
    Application objects, column-level permissions, other permission types,
    non-GRANT states, unresolved objects, and other securables remain blocked.
    This is an allowlist policy for existing public grants; it does not grant
    any new permission to public.
*/
IF EXISTS (
    SELECT 1
    FROM sys.database_permissions AS public_permission
    JOIN sys.database_principals AS public_principal
      ON public_principal.principal_id = public_permission.grantee_principal_id
    WHERE public_principal.name = N'public'
      AND NOT (
          (
              public_permission.class = 0
              AND public_permission.major_id = 0
              AND public_permission.minor_id = 0
              AND public_permission.state = 'G'
              AND public_permission.permission_name IN (
                  N'CONNECT',
                  N'VIEW ANY COLUMN ENCRYPTION KEY DEFINITION',
                  N'VIEW ANY COLUMN MASTER KEY DEFINITION'
              )
          )
          OR (
              public_permission.class = 1
              AND public_permission.minor_id = 0
              AND public_permission.permission_name = N'SELECT'
              AND public_permission.state = 'G'
              AND (
                  EXISTS (
                      SELECT 1
                      FROM sys.all_objects AS secured_object
                      JOIN sys.schemas AS secured_schema
                        ON secured_schema.schema_id = secured_object.schema_id
                      JOIN (VALUES
                          (N'objects'),
                          (N'all_objects'),
                          (N'tables'),
                          (N'columns'),
                          (N'schemas'),
                          (N'database_permissions'),
                          (N'database_principals'),
                          (N'sysquery_store_runtime_stats_2017'),
                          (N'sysexternal_data_sources_2017'),
                          (N'sysquery_store_query_hints_2019'),
                          (N'materialized_views'),
                          (N'sysquery_store_wait_stats_2019'),
                          (N'sysquery_store_runtime_stats_2019'),
                          (N'sysdatabase_principals_2021'),
                          (N'sysserver_principals_2021'),
                          (N'syscolumn_store_segments_2020'),
                          (N'sysquery_context_settings_2016'),
                          (N'sysquery_store_runtime_stats_interval_2016'),
                          (N'sysquery_store_runtime_stats_2016'),
                          (N'sysexternal_tables_2016'),
                          (N'sysexternal_file_formats_2016'),
                          (N'sysexternal_data_sources_2016'),
                          (N'syscolumns_2019'),
                          (N'pdw_permanent_table_mappings'),
                          (N'pdw_materialized_view_column_distribution_properties'),
                          (N'pdw_materialized_view_distribution_properties'),
                          (N'pdw_materialized_view_mappings'),
                          (N'pdw_table_mappings'),
                          (N'pdw_index_mappings'),
                          (N'pdw_column_distribution_properties'),
                          (N'pdw_table_distribution_properties'),
                          (N'json_indexes'),
                          (N'vector_indexes'),
                          (N'information_protection_label_mapping'),
                          (N'external_models'),
                          (N'json_index_paths'),
                          (N'external_governance_sensitivity_labels_mapping'),
                          (N'external_governance_classifications_mapping'),
                          (N'query_store_query_variant'),
                          (N'query_store_plan_feedback'),
                          (N'ledger_column_history'),
                          (N'ledger_table_history'),
                          (N'database_ledger_digest_locations'),
                          (N'external_job_streams'),
                          (N'external_streaming_jobs'),
                          (N'column_encryption_keys'),
                          (N'column_master_keys'),
                          (N'database_scoped_configurations'),
                          (N'database_role_members'),
                          (N'sql_modules'),
                          (N'triggers'),
                          (N'procedures'),
                          (N'views'),
                          (N'sysobjects'),
                          (N'syscolumns'),
                          (N'all_columns'),
                          (N'all_parameters'),
                          (N'all_sql_modules'),
                          (N'all_views'),
                          (N'allocation_units'),
                          (N'assemblies'),
                          (N'assembly_files'),
                          (N'assembly_modules'),
                          (N'assembly_references'),
                          (N'assembly_types'),
                          (N'asymmetric_keys'),
                          (N'certificates'),
                          (N'change_tracking_tables'),
                          (N'check_constraints'),
                          (N'column_encryption_key_values'),
                          (N'column_store_dictionaries'),
                          (N'column_store_row_groups'),
                          (N'column_store_segments'),
                          (N'column_type_usages'),
                          (N'column_xml_schema_collection_usages'),
                          (N'computed_columns'),
                          (N'conversation_endpoints'),
                          (N'conversation_groups'),
                          (N'conversation_priorities'),
                          (N'crypt_properties'),
                          (N'data_spaces'),
                          (N'database_audit_specification_details'),
                          (N'database_audit_specifications'),
                          (N'database_automatic_tuning_configurations'),
                          (N'database_automatic_tuning_mode'),
                          (N'database_automatic_tuning_options'),
                          (N'database_credentials'),
                          (N'database_files'),
                          (N'database_ledger_blocks'),
                          (N'database_ledger_transactions'),
                          (N'database_scoped_credentials'),
                          (N'default_constraints'),
                          (N'destination_data_spaces'),
                          (N'dm_db_column_store_row_group_physical_stats'),
                          (N'dm_distributed_exchange_stats'),
                          (N'dm_external_provider_certificate_info'),
                          (N'edge_constraint_clauses'),
                          (N'edge_constraints'),
                          (N'event_notifications'),
                          (N'events'),
                          (N'extended_procedures'),
                          (N'extended_properties'),
                          (N'external_data_sources'),
                          (N'external_file_formats'),
                          (N'external_governance_classification_attributes'),
                          (N'external_governance_classifications'),
                          (N'external_governance_sensitivity_classifications'),
                          (N'external_governance_sensitivity_labels'),
                          (N'external_language_files'),
                          (N'external_languages'),
                          (N'external_libraries'),
                          (N'external_libraries_installed'),
                          (N'external_library_files'),
                          (N'external_library_setup_errors'),
                          (N'external_stream_columns'),
                          (N'external_streams'),
                          (N'external_table_columns'),
                          (N'external_table_partitioning_columns'),
                          (N'external_table_schema_changed_mdsync'),
                          (N'external_tables'),
                          (N'filegroups'),
                          (N'filetable_system_defined_objects'),
                          (N'filetables'),
                          (N'foreign_key_columns'),
                          (N'foreign_keys'),
                          (N'fulltext_catalogs'),
                          (N'fulltext_index_catalog_usages'),
                          (N'fulltext_index_columns'),
                          (N'fulltext_index_fragments'),
                          (N'fulltext_indexes'),
                          (N'fulltext_stoplists'),
                          (N'fulltext_stopwords'),
                          (N'function_order_columns'),
                          (N'hash_indexes'),
                          (N'identity_columns'),
                          (N'index_columns'),
                          (N'index_resumable_operations'),
                          (N'indexes'),
                          (N'internal_partitions'),
                          (N'internal_tables'),
                          (N'key_constraints'),
                          (N'key_encryptions'),
                          (N'masked_columns'),
                          (N'memory_optimized_tables_internal_attributes'),
                          (N'message_type_xml_schema_collection_usages'),
                          (N'module_assembly_usages'),
                          (N'numbered_procedure_parameters'),
                          (N'numbered_procedures'),
                          (N'parameter_type_usages'),
                          (N'parameter_xml_schema_collection_usages'),
                          (N'parameters'),
                          (N'partition_functions'),
                          (N'partition_parameters'),
                          (N'partition_range_values'),
                          (N'partition_schemes'),
                          (N'partitions'),
                          (N'periods'),
                          (N'plan_guides'),
                          (N'query_context_settings'),
                          (N'query_store_plan'),
                          (N'query_store_plan_forcing_locations'),
                          (N'query_store_query'),
                          (N'query_store_query_hints'),
                          (N'query_store_query_text'),
                          (N'query_store_replicas'),
                          (N'query_store_runtime_stats'),
                          (N'query_store_runtime_stats_interval'),
                          (N'query_store_wait_stats'),
                          (N'registered_search_properties'),
                          (N'registered_search_property_lists'),
                          (N'remote_data_archive_databases'),
                          (N'remote_data_archive_tables'),
                          (N'remote_service_bindings'),
                          (N'routes'),
                          (N'security_policies'),
                          (N'security_predicates'),
                          (N'selective_xml_index_namespaces'),
                          (N'selective_xml_index_paths'),
                          (N'sensitivity_classifications'),
                          (N'sequences'),
                          (N'service_contract_message_usages'),
                          (N'service_contract_usages'),
                          (N'service_contracts'),
                          (N'service_message_types'),
                          (N'service_queue_usages'),
                          (N'service_queues'),
                          (N'services'),
                          (N'spatial_index_tessellations'),
                          (N'spatial_indexes'),
                          (N'sql_dependencies'),
                          (N'stats'),
                          (N'stats_columns'),
                          (N'symmetric_keys'),
                          (N'synonyms'),
                          (N'syscomments'),
                          (N'sysconstraints'),
                          (N'sysdepends'),
                          (N'sysfilegroups'),
                          (N'sysfiles'),
                          (N'sysforeignkeys'),
                          (N'sysfulltextcatalogs'),
                          (N'sysindexes'),
                          (N'sysindexkeys'),
                          (N'sysmembers'),
                          (N'syspermissions'),
                          (N'sysprotects'),
                          (N'sysreferences'),
                          (N'system_columns'),
                          (N'system_objects'),
                          (N'system_parameters'),
                          (N'system_sql_modules'),
                          (N'system_views'),
                          (N'systypes'),
                          (N'sysusers'),
                          (N'table_types'),
                          (N'time_zone_info'),
                          (N'transmission_queue'),
                          (N'trigger_events'),
                          (N'type_assembly_usages'),
                          (N'types'),
                          (N'xml_indexes'),
                          (N'xml_schema_attributes'),
                          (N'xml_schema_collections'),
                          (N'xml_schema_component_placements'),
                          (N'xml_schema_components'),
                          (N'xml_schema_elements'),
                          (N'xml_schema_facets'),
                          (N'xml_schema_model_groups'),
                          (N'xml_schema_namespaces'),
                          (N'xml_schema_types'),
                          (N'xml_schema_wildcard_namespaces'),
                          (N'xml_schema_wildcards')
                      ) AS approved_sys_object(object_name)
                        ON approved_sys_object.object_name = secured_object.name
                      WHERE secured_object.object_id = public_permission.major_id
                        AND secured_object.object_id IS NOT NULL
                        AND secured_object.name IS NOT NULL
                        AND secured_schema.name = N'sys'
                  )
                  OR (
                      OBJECT_SCHEMA_NAME(public_permission.major_id) = N'sys'
                      AND OBJECT_NAME(public_permission.major_id) IS NOT NULL
                      AND CONVERT(int, OBJECTPROPERTYEX(public_permission.major_id, 'IsMSShipped')) = 1
                      AND CONVERT(int, OBJECTPROPERTYEX(public_permission.major_id, 'IsView')) = 1
                      AND EXISTS (
                          SELECT 1
                          FROM (VALUES
                              (N'objects'),
                              (N'all_objects'),
                              (N'tables'),
                              (N'columns'),
                              (N'schemas'),
                              (N'database_permissions'),
                              (N'database_principals'),
                              (N'sysquery_store_runtime_stats_2017'),
                              (N'sysexternal_data_sources_2017'),
                              (N'sysquery_store_query_hints_2019'),
                              (N'materialized_views'),
                              (N'sysquery_store_wait_stats_2019'),
                              (N'sysquery_store_runtime_stats_2019'),
                              (N'sysdatabase_principals_2021'),
                              (N'sysserver_principals_2021'),
                              (N'syscolumn_store_segments_2020'),
                              (N'sysquery_context_settings_2016'),
                              (N'sysquery_store_runtime_stats_interval_2016'),
                              (N'sysquery_store_runtime_stats_2016'),
                              (N'sysexternal_tables_2016'),
                              (N'sysexternal_file_formats_2016'),
                              (N'sysexternal_data_sources_2016'),
                              (N'syscolumns_2019'),
                              (N'pdw_permanent_table_mappings'),
                              (N'pdw_materialized_view_column_distribution_properties'),
                              (N'pdw_materialized_view_distribution_properties'),
                              (N'pdw_materialized_view_mappings'),
                              (N'pdw_table_mappings'),
                              (N'pdw_index_mappings'),
                              (N'pdw_column_distribution_properties'),
                              (N'pdw_table_distribution_properties'),
                              (N'json_indexes'),
                              (N'vector_indexes'),
                              (N'information_protection_label_mapping'),
                              (N'external_models'),
                              (N'json_index_paths'),
                              (N'external_governance_sensitivity_labels_mapping'),
                              (N'external_governance_classifications_mapping'),
                              (N'query_store_query_variant'),
                              (N'query_store_plan_feedback'),
                              (N'ledger_column_history'),
                              (N'ledger_table_history'),
                              (N'database_ledger_digest_locations'),
                              (N'external_job_streams'),
                              (N'external_streaming_jobs'),
                              (N'column_encryption_keys'),
                              (N'column_master_keys'),
                              (N'database_scoped_configurations'),
                              (N'database_role_members'),
                              (N'sql_modules'),
                              (N'triggers'),
                              (N'procedures'),
                              (N'views'),
                              (N'sysobjects'),
                              (N'syscolumns'),
                              (N'all_columns'),
                              (N'all_parameters'),
                              (N'all_sql_modules'),
                              (N'all_views'),
                              (N'allocation_units'),
                              (N'assemblies'),
                              (N'assembly_files'),
                              (N'assembly_modules'),
                              (N'assembly_references'),
                              (N'assembly_types'),
                              (N'asymmetric_keys'),
                              (N'certificates'),
                              (N'change_tracking_tables'),
                              (N'check_constraints'),
                              (N'column_encryption_key_values'),
                              (N'column_store_dictionaries'),
                              (N'column_store_row_groups'),
                              (N'column_store_segments'),
                              (N'column_type_usages'),
                              (N'column_xml_schema_collection_usages'),
                              (N'computed_columns'),
                              (N'conversation_endpoints'),
                              (N'conversation_groups'),
                              (N'conversation_priorities'),
                              (N'crypt_properties'),
                              (N'data_spaces'),
                              (N'database_audit_specification_details'),
                              (N'database_audit_specifications'),
                              (N'database_automatic_tuning_configurations'),
                              (N'database_automatic_tuning_mode'),
                              (N'database_automatic_tuning_options'),
                              (N'database_credentials'),
                              (N'database_files'),
                              (N'database_ledger_blocks'),
                              (N'database_ledger_transactions'),
                              (N'database_scoped_credentials'),
                              (N'default_constraints'),
                              (N'destination_data_spaces'),
                              (N'dm_db_column_store_row_group_physical_stats'),
                              (N'dm_distributed_exchange_stats'),
                              (N'dm_external_provider_certificate_info'),
                              (N'edge_constraint_clauses'),
                              (N'edge_constraints'),
                              (N'event_notifications'),
                              (N'events'),
                              (N'extended_procedures'),
                              (N'extended_properties'),
                              (N'external_data_sources'),
                              (N'external_file_formats'),
                              (N'external_governance_classification_attributes'),
                              (N'external_governance_classifications'),
                              (N'external_governance_sensitivity_classifications'),
                              (N'external_governance_sensitivity_labels'),
                              (N'external_language_files'),
                              (N'external_languages'),
                              (N'external_libraries'),
                              (N'external_libraries_installed'),
                              (N'external_library_files'),
                              (N'external_library_setup_errors'),
                              (N'external_stream_columns'),
                              (N'external_streams'),
                              (N'external_table_columns'),
                              (N'external_table_partitioning_columns'),
                              (N'external_table_schema_changed_mdsync'),
                              (N'external_tables'),
                              (N'filegroups'),
                              (N'filetable_system_defined_objects'),
                              (N'filetables'),
                              (N'foreign_key_columns'),
                              (N'foreign_keys'),
                              (N'fulltext_catalogs'),
                              (N'fulltext_index_catalog_usages'),
                              (N'fulltext_index_columns'),
                              (N'fulltext_index_fragments'),
                              (N'fulltext_indexes'),
                              (N'fulltext_stoplists'),
                              (N'fulltext_stopwords'),
                              (N'function_order_columns'),
                              (N'hash_indexes'),
                              (N'identity_columns'),
                              (N'index_columns'),
                              (N'index_resumable_operations'),
                              (N'indexes'),
                              (N'internal_partitions'),
                              (N'internal_tables'),
                              (N'key_constraints'),
                              (N'key_encryptions'),
                              (N'masked_columns'),
                              (N'memory_optimized_tables_internal_attributes'),
                              (N'message_type_xml_schema_collection_usages'),
                              (N'module_assembly_usages'),
                              (N'numbered_procedure_parameters'),
                              (N'numbered_procedures'),
                              (N'parameter_type_usages'),
                              (N'parameter_xml_schema_collection_usages'),
                              (N'parameters'),
                              (N'partition_functions'),
                              (N'partition_parameters'),
                              (N'partition_range_values'),
                              (N'partition_schemes'),
                              (N'partitions'),
                              (N'periods'),
                              (N'plan_guides'),
                              (N'query_context_settings'),
                              (N'query_store_plan'),
                              (N'query_store_plan_forcing_locations'),
                              (N'query_store_query'),
                              (N'query_store_query_hints'),
                              (N'query_store_query_text'),
                              (N'query_store_replicas'),
                              (N'query_store_runtime_stats'),
                              (N'query_store_runtime_stats_interval'),
                              (N'query_store_wait_stats'),
                              (N'registered_search_properties'),
                              (N'registered_search_property_lists'),
                              (N'remote_data_archive_databases'),
                              (N'remote_data_archive_tables'),
                              (N'remote_service_bindings'),
                              (N'routes'),
                              (N'security_policies'),
                              (N'security_predicates'),
                              (N'selective_xml_index_namespaces'),
                              (N'selective_xml_index_paths'),
                              (N'sensitivity_classifications'),
                              (N'sequences'),
                              (N'service_contract_message_usages'),
                              (N'service_contract_usages'),
                              (N'service_contracts'),
                              (N'service_message_types'),
                              (N'service_queue_usages'),
                              (N'service_queues'),
                              (N'services'),
                              (N'spatial_index_tessellations'),
                              (N'spatial_indexes'),
                              (N'sql_dependencies'),
                              (N'stats'),
                              (N'stats_columns'),
                              (N'symmetric_keys'),
                              (N'synonyms'),
                              (N'syscomments'),
                              (N'sysconstraints'),
                              (N'sysdepends'),
                              (N'sysfilegroups'),
                              (N'sysfiles'),
                              (N'sysforeignkeys'),
                              (N'sysfulltextcatalogs'),
                              (N'sysindexes'),
                              (N'sysindexkeys'),
                              (N'sysmembers'),
                              (N'syspermissions'),
                              (N'sysprotects'),
                              (N'sysreferences'),
                              (N'system_columns'),
                              (N'system_objects'),
                              (N'system_parameters'),
                              (N'system_sql_modules'),
                              (N'system_views'),
                              (N'systypes'),
                              (N'sysusers'),
                              (N'table_types'),
                              (N'time_zone_info'),
                              (N'transmission_queue'),
                              (N'trigger_events'),
                              (N'type_assembly_usages'),
                              (N'types'),
                              (N'xml_indexes'),
                              (N'xml_schema_attributes'),
                              (N'xml_schema_collections'),
                              (N'xml_schema_component_placements'),
                              (N'xml_schema_components'),
                              (N'xml_schema_elements'),
                              (N'xml_schema_facets'),
                              (N'xml_schema_model_groups'),
                              (N'xml_schema_namespaces'),
                              (N'xml_schema_types'),
                              (N'xml_schema_wildcard_namespaces'),
                              (N'xml_schema_wildcards')
                          ) AS approved_sys_object_meta(object_name)
                          WHERE approved_sys_object_meta.object_name = OBJECT_NAME(public_permission.major_id)
                      )
                  )
              )
          )
      )
)
    THROW 51018, 'Database public role has an unapproved direct permission or state; stop for DBA review.', 1;

/* Ownership can provide access outside the object-level permission allowlist. */
IF EXISTS (
    SELECT 1
    FROM master.sys.databases AS database_metadata
    WHERE database_metadata.database_id = DB_ID()
      AND database_metadata.owner_sid = @LoginSid
)
    THROW 51019, 'TEST login owns DataQualityDB; stop for DBA review.', 1;

IF @UserId IS NOT NULL AND EXISTS (
    SELECT 1
    FROM sys.schemas AS schema_metadata
    WHERE schema_metadata.principal_id = @UserId
)
    THROW 51020, 'TEST user owns one or more database schemas; stop for DBA review.', 1;

IF @UserId IS NOT NULL AND EXISTS (
    SELECT 1
    FROM sys.objects AS object_metadata
    WHERE object_metadata.principal_id = @UserId
)
    THROW 51021, 'TEST user owns one or more database objects; stop for DBA review.', 1;

/*
    Allow only the direct object permissions this script itself provisions.
    Column-level permissions, permissions on any other object, and every
    non-GRANT state (including DENY, GRANT_WITH_GRANT_OPTION, and REVOKE)
    require DBA review. The list is intentionally object/action based so an
    approved prior run can pass without allowing broader grants.
*/
DECLARE @AllowedObjectPermissions TABLE (
    schema_name sysname NOT NULL,
    object_name sysname NOT NULL,
    permission_name sysname NOT NULL,
    PRIMARY KEY (schema_name, object_name, permission_name)
);

INSERT INTO @AllowedObjectPermissions (schema_name, object_name, permission_name)
VALUES
    (N'staging_test', N'RawRetailTransactions', N'SELECT'),
    (N'staging_test', N'RawRetailTransactions', N'INSERT'),
    (N'staging_test', N'RawRetailTransactions', N'DELETE'),
    (N'staging_test', N'vw_TestRawRetailTransactions', N'SELECT'),
    (N'etl_test', N'ETLSourceFiles', N'SELECT'),
    (N'etl_test', N'ETLSourceFiles', N'INSERT'),
    (N'etl_test', N'ETLSourceFiles', N'UPDATE'),
    (N'etl_test', N'ETLSourceFiles', N'DELETE'),
    (N'etl_test', N'ETLExecutionLog', N'SELECT'),
    (N'etl_test', N'ETLExecutionLog', N'INSERT'),
    (N'etl_test', N'ETLExecutionLog', N'UPDATE'),
    (N'etl_test', N'ETLExecutionLog', N'DELETE'),
    (N'etl_test', N'ETLDataQualityResults', N'SELECT'),
    (N'etl_test', N'ETLDataQualityResults', N'INSERT'),
    (N'etl_test', N'ETLDataQualityResults', N'DELETE'),
    (N'etl_test', N'ETLDuplicateRecords', N'SELECT'),
    (N'etl_test', N'ETLDuplicateRecords', N'INSERT'),
    (N'etl_test', N'ETLDuplicateRecords', N'DELETE'),
    (N'etl_test', N'ETLRejectRecords', N'SELECT'),
    (N'etl_test', N'ETLRejectRecords', N'INSERT'),
    (N'etl_test', N'ETLRejectRecords', N'UPDATE'),
    (N'etl_test', N'ETLRejectRecords', N'DELETE'),
    (N'etl_test', N'ETLRejectCorrections', N'SELECT'),
    (N'etl_test', N'ETLRejectCorrections', N'INSERT'),
    (N'etl_test', N'ETLRejectCorrections', N'UPDATE'),
    (N'etl_test', N'ETLRejectCorrections', N'DELETE'),
    (N'etl_test', N'ETLBusinessExceptions', N'SELECT'),
    (N'etl_test', N'ETLBusinessExceptions', N'INSERT'),
    (N'etl_test', N'ETLBusinessExceptions', N'DELETE'),
    (N'dw_test', N'DimDate', N'SELECT'),
    (N'dw_test', N'DimDate', N'INSERT'),
    (N'dw_test', N'DimCountry', N'SELECT'),
    (N'dw_test', N'DimCountry', N'INSERT'),
    (N'dw_test', N'DimCustomer', N'SELECT'),
    (N'dw_test', N'DimCustomer', N'INSERT'),
    (N'dw_test', N'DimProductService', N'SELECT'),
    (N'dw_test', N'DimProductService', N'INSERT'),
    (N'dw_test', N'FactRetailTransactions', N'SELECT'),
    (N'dw_test', N'FactRetailTransactions', N'INSERT'),
    (N'dw_test', N'FactRetailTransactions', N'DELETE'),
    (N'mart_test', N'vw_ETLRunMonitoring', N'SELECT'),
    (N'mart_test', N'vw_DataQualityMonitoring', N'SELECT'),
    (N'mart_test', N'vw_DataQualitySummary', N'SELECT'),
    (N'mart_test', N'vw_DailySalesSummary', N'SELECT'),
    (N'mart_test', N'vw_ProductSalesSummary', N'SELECT'),
    (N'mart_test', N'vw_CountrySalesSummary', N'SELECT');

IF @UserId IS NOT NULL AND EXISTS (
    SELECT 1
    FROM sys.database_permissions AS existing_permission
    LEFT JOIN sys.objects AS secured_object
      ON existing_permission.class = 1
     AND secured_object.object_id = existing_permission.major_id
    LEFT JOIN sys.schemas AS secured_schema
      ON secured_schema.schema_id = secured_object.schema_id
    LEFT JOIN @AllowedObjectPermissions AS allowed_permission
      ON allowed_permission.schema_name COLLATE DATABASE_DEFAULT
       = secured_schema.name COLLATE DATABASE_DEFAULT
     AND allowed_permission.object_name COLLATE DATABASE_DEFAULT
       = secured_object.name COLLATE DATABASE_DEFAULT
     AND allowed_permission.permission_name COLLATE DATABASE_DEFAULT
       = existing_permission.permission_name COLLATE DATABASE_DEFAULT
    WHERE existing_permission.grantee_principal_id = @UserId
      AND existing_permission.class = 1
      AND (
          existing_permission.minor_id <> 0
          OR existing_permission.state <> 'G'
          OR allowed_permission.object_name IS NULL
      )
)
    THROW 51017, 'Existing direct object permissions exceed the approved TEST allowlist.', 1;

BEGIN TRY
    BEGIN TRANSACTION;

    IF @UserId IS NULL
    BEGIN
        CREATE USER [etl_test_runner]
            FOR LOGIN [etl_test_runner]
            WITH DEFAULT_SCHEMA = [etl_test];
    END;

    /* Staging fixture lifecycle and the TEST staging view. */
    GRANT SELECT, INSERT, DELETE
        ON OBJECT::[staging_test].[RawRetailTransactions]
        TO [etl_test_runner];
    GRANT SELECT
        ON OBJECT::[staging_test].[vw_TestRawRetailTransactions]
        TO [etl_test_runner];
    GRANT SELECT, INSERT, UPDATE, DELETE
        ON OBJECT::[etl_test].[ETLSourceFiles]
        TO [etl_test_runner];

    /* Run lifecycle and integration-test assertions. */
    GRANT SELECT, INSERT, UPDATE, DELETE
        ON OBJECT::[etl_test].[ETLExecutionLog]
        TO [etl_test_runner];

    /* Duplicate detection and its DQ evidence. */
    GRANT SELECT, INSERT, DELETE
        ON OBJECT::[etl_test].[ETLDataQualityResults]
        TO [etl_test_runner];
    GRANT SELECT, INSERT, DELETE
        ON OBJECT::[etl_test].[ETLDuplicateRecords]
        TO [etl_test_runner];

    /* Reject and correction lifecycle, including test cleanup. */
    GRANT SELECT, INSERT, UPDATE, DELETE
        ON OBJECT::[etl_test].[ETLRejectRecords]
        TO [etl_test_runner];
    GRANT SELECT, INSERT, UPDATE, DELETE
        ON OBJECT::[etl_test].[ETLRejectCorrections]
        TO [etl_test_runner];
    GRANT SELECT, INSERT, DELETE
        ON OBJECT::[etl_test].[ETLBusinessExceptions]
        TO [etl_test_runner];

    /* Dimension lookup/loading and Fact insert/assertion/cleanup paths. */
    GRANT SELECT, INSERT ON OBJECT::[dw_test].[DimDate] TO [etl_test_runner];
    GRANT SELECT, INSERT ON OBJECT::[dw_test].[DimCountry] TO [etl_test_runner];
    GRANT SELECT, INSERT ON OBJECT::[dw_test].[DimCustomer] TO [etl_test_runner];
    GRANT SELECT, INSERT ON OBJECT::[dw_test].[DimProductService] TO [etl_test_runner];
    GRANT SELECT, INSERT, DELETE
        ON OBJECT::[dw_test].[FactRetailTransactions]
        TO [etl_test_runner];

    /* Read-only TEST Data Mart dashboard surface. */
    GRANT SELECT ON OBJECT::[mart_test].[vw_ETLRunMonitoring] TO [etl_test_runner];
    GRANT SELECT ON OBJECT::[mart_test].[vw_DataQualityMonitoring] TO [etl_test_runner];
    GRANT SELECT ON OBJECT::[mart_test].[vw_DataQualitySummary] TO [etl_test_runner];
    GRANT SELECT ON OBJECT::[mart_test].[vw_DailySalesSummary] TO [etl_test_runner];
    GRANT SELECT ON OBJECT::[mart_test].[vw_ProductSalesSummary] TO [etl_test_runner];
    GRANT SELECT ON OBJECT::[mart_test].[vw_CountrySalesSummary] TO [etl_test_runner];

    COMMIT TRANSACTION;
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
GO

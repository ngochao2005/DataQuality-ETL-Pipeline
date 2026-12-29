/*
    READ-ONLY diagnostic query for DataQualityDB public permissions.
    Run in SSMS with database context set to DataQualityDB.
    Contains only a single SELECT statement (no USE, SET, DECLARE, DDL, DML,
    GRANT, DENY, or REVOKE).
*/
WITH ApprovedSysObjects AS (
    SELECT object_name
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
    ) AS v(object_name)
),
Inventory AS (
    SELECT
        p.class,
        p.class_desc,
        p.major_id,
        p.minor_id,
        p.permission_name,
        p.state,
        p.state_desc,
        CASE
            WHEN p.class = 1 THEN COALESCE(ss.name, OBJECT_SCHEMA_NAME(p.major_id))
            ELSE NULL
        END AS schema_name,
        CASE
            WHEN p.class = 1 THEN COALESCE(so.name, OBJECT_NAME(p.major_id))
            ELSE NULL
        END AS object_name,
        CONVERT(int, OBJECTPROPERTYEX(p.major_id, 'IsMSShipped')) AS is_ms_shipped,
        CONVERT(int, OBJECTPROPERTYEX(p.major_id, 'IsView')) AS is_view,
        CASE WHEN so.object_id IS NOT NULL THEN 1 ELSE 0 END AS resolved_in_all_objects
    FROM sys.database_permissions AS p
    JOIN sys.database_principals AS pr
      ON pr.principal_id = p.grantee_principal_id
    LEFT JOIN sys.all_objects AS so
      ON p.class = 1
     AND so.object_id = p.major_id
    LEFT JOIN sys.schemas AS ss
      ON ss.schema_id = so.schema_id
    WHERE pr.name = N'public'
)
SELECT
    i.class,
    i.class_desc,
    i.major_id,
    i.minor_id,
    i.schema_name,
    i.object_name,
    i.permission_name,
    i.state,
    i.state_desc,
    i.is_ms_shipped,
    i.is_view,
    i.resolved_in_all_objects,
    CASE
        WHEN i.class = 0
         AND i.major_id = 0
         AND i.minor_id = 0
         AND i.state = 'G'
         AND i.permission_name IN (
             N'CONNECT',
             N'VIEW ANY COLUMN ENCRYPTION KEY DEFINITION',
             N'VIEW ANY COLUMN MASTER KEY DEFINITION'
         )
            THEN N'APPROVED'
        WHEN i.class = 1
         AND i.minor_id = 0
         AND i.permission_name = N'SELECT'
         AND i.state = 'G'
         AND i.schema_name = N'sys'
         AND i.object_name IS NOT NULL
         AND (
             i.resolved_in_all_objects = 1
             OR (i.is_ms_shipped = 1 AND i.is_view = 1)
         )
         AND EXISTS (
             SELECT 1
             FROM ApprovedSysObjects AS a
             WHERE a.object_name = i.object_name
         )
            THEN N'APPROVED'
        WHEN i.class = 1
         AND i.minor_id = 0
         AND i.permission_name = N'SELECT'
         AND i.state = 'G'
         AND i.schema_name = N'sys'
         AND i.object_name IS NOT NULL
         AND i.is_ms_shipped = 1
         AND i.is_view = 1
            THEN N'VALID_SYSTEM_VIEW_NOT_ALLOWLISTED'
        ELSE N'UNRESOLVED_OR_INVALID'
    END AS classification,
    CASE
        WHEN i.class = 0
         AND i.major_id = 0
         AND i.minor_id = 0
         AND i.state = 'G'
         AND i.permission_name IN (
             N'CONNECT',
             N'VIEW ANY COLUMN ENCRYPTION KEY DEFINITION',
             N'VIEW ANY COLUMN MASTER KEY DEFINITION'
         )
            THEN N'Allowed database-level public metadata grant'
        WHEN i.class = 1
         AND i.minor_id = 0
         AND i.permission_name = N'SELECT'
         AND i.state = 'G'
         AND i.schema_name = N'sys'
         AND i.object_name IS NOT NULL
         AND (
             i.resolved_in_all_objects = 1
             OR (i.is_ms_shipped = 1 AND i.is_view = 1)
         )
         AND EXISTS (
             SELECT 1
             FROM ApprovedSysObjects AS a
             WHERE a.object_name = i.object_name
         )
            THEN N'Matches 232-name explicit sys allowlist'
        WHEN i.class = 1
         AND i.minor_id = 0
         AND i.permission_name = N'SELECT'
         AND i.state = 'G'
         AND i.schema_name = N'sys'
         AND i.object_name IS NOT NULL
         AND i.is_ms_shipped = 1
         AND i.is_view = 1
            THEN N'Verified sys view (IsMSShipped=1, IsView=1) missing from 232-name allowlist'
        WHEN i.class = 1 AND i.object_name IS NULL
            THEN N'Object name could not be resolved'
        WHEN i.class = 1 AND i.schema_name <> N'sys'
            THEN N'Non-sys schema object permission on public'
        WHEN i.class = 1 AND i.minor_id <> 0
            THEN N'Column-level permission on public'
        WHEN i.class = 1 AND i.permission_name <> N'SELECT'
            THEN N'Non-SELECT permission on object for public'
        WHEN i.state <> 'G'
            THEN N'Non-GRANT permission state on public'
        WHEN i.class NOT IN (0, 1)
            THEN N'Unapproved securable class on public'
        ELSE N'Does not satisfy guard requirements'
    END AS reason
FROM Inventory AS i
ORDER BY classification DESC, i.class, i.schema_name, i.object_name, i.major_id, i.permission_name;

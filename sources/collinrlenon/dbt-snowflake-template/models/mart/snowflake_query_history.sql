select
    -- Identifiers
    query_id                                                    as query_id,
    schema_id                                                   as schema_id,
    database_id                                                 as database_id,
    warehouse_id                                                as warehouse_id,
    user_database_id                                            as user_database_id,
    user_schema_id                                              as user_schema_id,

    -- Timestamps
    start_time                                                  as start_time,
    end_time                                                    as end_time,

    -- Metadata
    query_tag                                                   as query_tag,
    query_text                                                  as query_text,
    query_type                                                  as query_type,
    {{ convert_time_unit('ms', 's', 'total_elapsed_time') }}    as elapsed_time_seconds,
    {{ convert_time_unit('ms', 's', 'execution_time') }}        as execution_time_seconds,
    {{ convert_time_unit('ms', 's', 'compilation_time') }}      as compilation_time_seconds,
    schema_name                                                 as schema_name,
    database_name                                               as database_name,
    warehouse_name                                              as warehouse_name,
    warehouse_size                                              as warehouse_size,
    warehouse_type                                              as warehouse_type,
    user_name                                                   as user_name,
    user_type                                                   as user_type,
    user_database_name                                          as user_database_name,
    user_schema_name                                            as user_schema_name,
    role_name                                                   as role_name,
    role_type                                                   as role_type,
    execution_status                                            as execution_status,
    rows_deleted                                                as rows_deleted,
    rows_inserted                                               as rows_inserted,
    rows_updated                                                as rows_updated,
    bytes_scanned                                               as bytes_scanned,
    bytes_written                                               as bytes_written,
    to_decimal(credits_used_cloud_services, 38, 10)             as credits_used_cloud_services,
    error_code                                                  as error_code,
    error_message                                               as error_message,
    partitions_scanned                                          as partitions_scanned,
    partitions_total                                            as partitions_total

from {{ ref('src__snowflake_query_history') }}
order by start_time desc
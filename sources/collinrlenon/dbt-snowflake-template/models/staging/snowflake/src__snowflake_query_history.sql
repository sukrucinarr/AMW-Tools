select *
from {{ source('account_usage', 'query_history') }}

{% if is_incremental() %}
    where end_time > (select max(end_time) from {{ this }} )
{% endif %}
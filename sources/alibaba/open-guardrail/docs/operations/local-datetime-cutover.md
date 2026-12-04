# Date and time checks for a new database

The public distribution supports SQLite and PostgreSQL. Start the first user
version with a new database. API timestamps are Unix seconds.

## SQLite

Choose and keep a stable process timezone. For SQLite's timezone-less
`DATETIME` columns, use a zone without daylight-saving transitions (otherwise
Runs whose deadline crosses a DST transition will fail SQLite's `unixepoch()`
`CHECK` constraint and wall-clock deadline arithmetic). For
example, start the service with `TZ=UTC ./open-guardrail serve --data-dir ./data`
from a native archive. Create a Run through the CLI or API, then inspect the
database with `sqlite3`:

```sh
TZ=UTC sqlite3 ./data/guardrail.db "SELECT created_at, unixepoch(created_at, 'utc') AS api_seconds, datetime('now','localtime') AS local_now FROM guardrail_run ORDER BY id DESC LIMIT 1;"
```

Compare `api_seconds` with the Run's API `createdAt` field. The displayed
`created_at` should use the selected local zone. If no Run exists, create one
before querying. For a zone other than UTC, use that same `TZ` for both the
service and this query. Keep it stable for future reads and writes.

## PostgreSQL

`TIMESTAMPTZ` stores an instant; its display zone follows the database
session. After creating a Run, connect with `psql` using the configured DSN:

```sql
SHOW TIME ZONE;
SELECT created_at, EXTRACT(EPOCH FROM created_at)::BIGINT AS api_seconds
FROM guardrail_run ORDER BY id DESC LIMIT 1;
```

Compare `api_seconds` with the Run's API `createdAt`. Set the PostgreSQL
session timezone separately if query results should display in another zone.
Changing the service process `TZ` does not set the PostgreSQL session zone.

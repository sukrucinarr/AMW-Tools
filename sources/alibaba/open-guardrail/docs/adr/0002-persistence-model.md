# ADR 0002: Numeric storage keys and revision-owned drafts

Status: accepted.

## Identifiers and relationships

All model tables use generated integer `id` primary keys. SQLite uses
`INTEGER ... AUTOINCREMENT`; PostgreSQL uses `BIGINT ... AS IDENTITY`.
In `auto` mode, Goose records the migration version.

Stored instants use the deployment's local timezone in SQLite `DATETIME`
columns (`submission.payload_json` retains the exact RFC3339 value) and
`TIMESTAMPTZ` in PostgreSQL. PostgreSQL preserves the instant; its displayed
timezone follows the database session. SQLite constraints use `unixepoch()`,
requiring SQLite 3.38+ (satisfied by the embedded `modernc.org/sqlite`).
Duration fields such as `run_ttl_seconds` remain integer seconds. API time
fields continue to use Unix seconds. SQLite deployments must keep the process
local timezone stable across writes and reads. Timezone-less columns cannot
disambiguate repeated wall times during a daylight-saving transition, and a
Run spanning a DST jump will fail the SQLite `unixepoch()` `CHECK` constraint;
use a zone without such transitions. First-version checks for a new database are in
[`../operations/local-datetime-cutover.md`](../operations/local-datetime-cutover.md).

Public identifiers remain stable unique business columns:
`workspace.workspace_id`, `project.project_id`, `policy.policy_id`,
`policy_revision.policy_revision_id`, `guardrail_run.run_id` and
`submission.submission_id`. HTTP and CLI identifiers remain strings. SQL
repositories resolve those identifiers at the storage boundary and project them
back into responses; numeric keys are never substituted into public IDs.

Record relationships use integer keys. Scope columns reference Workspace and
Project integer keys. Scene keys, check IDs and requirement IDs remain natural
identifiers. Polymorphic audit/idempotency `resource_id` values remain public
business identifiers. Credential hashes stay unique, and no extra business ID is
introduced for Scene, Evidence, Session, Audit or Run credentials.

Draft-save audit events identify the edited Revision: `resource_type=revision`
and `resource_id` is its string business ID. The audit row's integer `id` is a
separate storage key.

## Policy and Revision

Policy stores identity, ownership, name, lifecycle and the active Revision pointer.
Rule content belongs to `policy_revision`:

| Field | DRAFT | PUBLISHED |
|---|---|---|
| `revision_number` | NULL | Positive, increasing per Policy |
| `yaml` | Editable; may be incomplete | Validated and immutable |
| `canonical_json`, `digest` | NULL | Computed at publication, immutable |
| `updated_by`, `updated_at` | Updated on save | Final publication actor/time |
| `published_by`, `published_at` | NULL | Publication actor/time |

A partial unique index permits at most one DRAFT per Policy. Saving edits that
same row. Publication locks the parent, checks the exact reviewed YAML, assigns
one number and changes the row to PUBLISHED without changing its identity.
The next edit creates a new DRAFT. Published rows cannot be updated or deleted.
Only published Revisions may be active. Every new Run freezes the selected
Revision's YAML and canonical JSON in `guardrail_run.spec_yaml` and
`spec_canonical_json`. Draft Runs preserve the tested content when the Draft
changes or is published. Runs created before this change may have NULL snapshot
columns and continue to read from their Revision. Draft Run reads omit source
metadata and publication fields, while `updated_by` and `updated_at` continue
to describe the current Revision row rather than the frozen Run content.
Published history still excludes Drafts.

Trusted direct publication creates a PUBLISHED row without modifying an existing
human draft. Publication and activation remain separate operations. Policy
responses expose metadata only. Draft read/save endpoints return a Revision in
state DRAFT; published history excludes drafts. Publication metadata
is absent from Draft responses and required when publishing.

## Run finalization

`guardrail_run` owns `result_verdict`, `decision_verdict` and
`decision_expires_at`. There are no separate `run_result` or `decision` tables.
All three fields are NULL while OPEN and required in terminal states. Normal
finalization stores the final Submission pointer and result atomically; expiry
stores UNKNOWN/DENY. Decision validity is computed from the frozen
`decision_ttl_seconds` and `finished_at` or `expired_at`. Terminal Runs remain
immutable. Submission and Evidence retain immutable history, while the separate
Run credential may be rotated only while the Run is OPEN and before its deadline.

The idempotency table records committed resource mappings in the same transaction
as the resource. Its redundant single-value `state` column is removed. Run and
Submission idempotency remains enforced in their own tables.

## Initialization

Each supported database has a `00001_initial.sql` for its base schema. Later
numbered migrations add the remaining tables and schema changes. In `auto`
mode, Goose applies the migration chain and records the applied versions. There
is no historical schema conversion or data backfill.

With automatic initialization the service installs the schema before opening
its listener and rejects a migration version newer than the embedded chain.
`external` mode requires a compatible schema prepared in advance, but does not
run migrations or require migration-version records.

The first user version starts with a new database. Historical development
schemas with integer-second time columns are outside the supported setup path.

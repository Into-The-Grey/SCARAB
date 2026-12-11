# Database architecture

SCARAB uses a per-user SQLite database managed by SQLAlchemy 2.x and Alembic.
`DatabaseManager` owns engine creation, SQLite foreign-key enforcement, migration execution,
transaction-scoped sessions, seeding, health checks, and disposal.

## Schema

- `categories`: stable category identifier, display name, description, and restricted flag.
- `risk_classifications`: stable numeric level and identifier, review requirements, and
  research restrictions.
- `app_settings`: JSON-encoded preference values keyed by setting name.
- `audit_events`: structured local event fields for category, action, record/revision
  references, severity, and result, alongside legacy-compatible event details.
- `alembic_version`: Alembic schema version.
- `scripts`, `tags`, and `script_tags`: ordinary local Arduino development records and labels.
- `script_revisions`: immutable source and metadata snapshots with sequential numbering and
  SHA-256 checksums.
- `research_revisions`: immutable metadata-only snapshots with checksums and provenance;
  this table has no executable source column.
- `revision_titles`, `history_checkpoints`, `revision_bookmarks`, and
  `revision_annotations`: mutable user-managed references kept separate from immutable
  revision snapshots.
- `script_drafts`: separately persisted autosave and recovery data; draft saves do not create
  committed revisions.
- `research_records`: documentation-only observations, references, and defensive notes. This
  table has no executable source column and has separate metadata search.
- `script_search` and `research_search`: independent FTS5 indexes where SQLite supports FTS5.
- `board_profiles`, `hardware_inventory`, `hardware_connection_events`, and
  `hardware_diagnostic_sessions`: local device/profile metadata, bounded observations, and
  diagnostic-session summaries introduced by `0004_interface`. Hardware records have no
  relationship to script execution or restricted research. Device serial numbers are not
  persisted as inventory fields. Metadata-only diagnostics record local checks; receive-only
  serial output remains transient and is never stored in these tables.

`migrations/versions/0001_foundation.py` defines the existing foundation,
`migrations/versions/0002_repository.py` adds the repository schema and restrictions, and
`migrations/versions/0003_chronicle.py` adds provenance, metadata checksums, research
revisions, Chronicle references, and immutability triggers. `migrations/versions/0004_interface.py`
adds the hardware inventory and monitoring schema without changing prior record data.
Application startup upgrades to `head`, then uses primary-key-based `merge` operations to
seed catalog metadata without duplicating entries. Multi-step operations run inside
transaction-scoped sessions. SQLite foreign keys and database triggers reinforce the
application-service rules that prevent restricted research from becoming a script.
The wheel bundles the Alembic configuration and migration directory under `scarab/`; installed
applications use those resources, while source-tree development continues to use the repository
root migration directory.

Tests use disposable file-backed databases and verify migration from the v0.1 schema,
parameterized operations, index fallback, and source/research separation. See
[repository architecture](REPOSITORY_ARCHITECTURE.md) for search, revision, and policy flows.
New snapshots receive predecessor references and metadata hashes. Legacy snapshots retain
unknown checksums rather than being presented as verified. Integrity verification does not
repair repository content; it records its own audit start and completion/cancellation events.

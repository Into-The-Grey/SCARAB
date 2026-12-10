# Database architecture

SCARAB 0.1.0 uses a per-user SQLite database managed by SQLAlchemy 2.x and Alembic.
`DatabaseManager` owns engine creation, SQLite foreign-key enforcement, migration execution,
transaction-scoped sessions, seeding, health checks, and disposal.

## Initial schema

- `categories`: stable category identifier, display name, description, and restricted flag.
- `risk_classifications`: stable numeric level and identifier, review requirements, and
  research restrictions.
- `app_settings`: JSON-encoded preference values keyed by setting name.
- `audit_events`: local event type, details, and timestamp.
- `alembic_version`: Alembic schema version.

`migrations/versions/0001_foundation.py` defines the initial schema. Application startup
upgrades to `head`, then uses primary-key-based `merge` operations to seed catalog metadata
without duplicating entries. Tests use disposable file-backed databases. No script-record
schema is included in this milestone.

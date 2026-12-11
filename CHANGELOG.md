# Changelog

## Unreleased — INTERFACE

- Added passive local hardware inventory, board profiles, opt-in monitoring, and saved-metadata
  diagnostics without linking devices to the source catalog or Research Vault.
- Added paginated inventory and connection history with stable sorting and selection, preserving
  unsaved inspector edits across pages.
- Isolated simulated observations from physical inventory writes, stopped copying port names and
  locations into new history events, and hardened the explicit receive-only viewer's port checks.
- Added Carbon hardware status colors with text labels and opt-in, rate-limited notifications.
  Published synthetic measurements and the pending native and physical acceptance checklist in
  the [INTERFACE report](docs/development/MILESTONE_0.4_IMPLEMENTATION_REPORT.md).

## 0.3.0

- Added immutable revision provenance, checksums, predecessor links, and separate research-document revisions.
- Added the Chronicle history workspace with text/metadata comparison, snapshots, timeline, checkpoints, bookmarks, annotations, and safe restore-as-new-revision.
- Added read-only integrity verification and a paginated, filterable audit explorer with sanitized JSON export.
- Preserved restricted research as documentation-only data with no executable source or conversion path.
- Added Chronicle comparison preferences, migration coverage, and focused UI/service regression tests.

## 0.2.0

- Added the local script repository, metadata inspector, tags, favorites, filters, Trash, and
  revisioned persistence.
- Added a native Arduino/C++ editor with syntax highlighting, tabs, configurable preferences,
  autosave drafts, recovery, and revision preview/compare/restore.
- Added benign templates, safe local `.ino` import/export, and metadata-only research export.
- Kept restricted research separate from executable source and unavailable to the editor.
- Added migration, service, UI, boundary, import/export, and template regression tests.

## 0.1.0 - 2026-12-09

- Established the Python 3.12+ and PySide6 desktop application foundation.
- Added Carbon-inspired native navigation, workspaces, theme switching, and IBM Plex assets.
- Added SQLite/Alembic setup, local preferences, category and risk metadata, and audit events.
- Added automated tests, Ruff checks, cross-platform CI, and development documentation.
- Explicitly deferred operational payloads, source editing, and firmware deployment.

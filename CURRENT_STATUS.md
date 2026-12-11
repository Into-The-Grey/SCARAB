# Current status

## Milestone

**SCARAB 0.4.0 INTERFACE** — supplementary local audit completed on `feature/v0.4.0-interface`.
The v0.3.0 baseline passed. Hardware persistence, passive discovery, inventory/profile UI,
cancellable monitoring, metadata-only diagnostics, and explicit receive-only observation are
implemented and locally verified. The version remains 0.3.0. Original-spec gaps, physical-device,
native notification, accessibility, and
Windows/Linux acceptance remain open; see [`ROADMAP.md`](ROADMAP.md) and the
[0.4.0 implementation report](docs/development/MILESTONE_0.4_IMPLEMENTATION_REPORT.md).

## Delivered

- Local-first PySide6 desktop shell with nine navigable workspaces and persistent preferences.
- SQLite persistence and migration for script records, tags, revisions, drafts, and isolated
  documentation-only research records.
- Model/view library with combined search and filters, favorites, bulk category/tag assignment,
  archive/Trash/restore, and confirmed permanent deletion.
- Native QPlainTextEdit/C++ syntax highlighter, multi-document tabs, persistent editor settings,
  drafts/recovery, and revision history with restore-as-new-revision.
- Benign built-in Arduino templates, documentation templates, and local UTF-8 `.ino` import/export.
- Four Carbon-inspired themes, semantic tokens, bundled IBM Plex fonts/icons, and accessible names.
- Focused persistence, UI, safety-boundary, import/export, and template tests.
- Immutable script and documentation-history provenance, checksums, and integrity checks.
- Chronicle comparison, checkpoints, bookmarks, annotations, filtered timelines, and
  restore-as-new-revision workflows.
- Paginated, filterable local audit explorer with sanitized JSON export and persisted
  comparison preferences.
- Structured template metadata, read-only retention previews with storage estimates, and
  a cancellable integrity dashboard with search-index checks and sanitized diagnostics.
- Additive `0004_interface` hardware schema for board profiles, inventory, connection events,
  and diagnostic sessions. Bundled profiles are protected in the service and SQLite layers.
- Passive OS USB enumeration, serial-port enumeration without opening ports, conservative
  identity suggestions, and inventory/event persistence with duplicate-transition suppression.
- Cancellable background monitoring with opt-in polling/startup settings, simulated-device
  labeling, profile management, connection-history filters, and metadata-only diagnostics.
- Uncapped inventory and connection-history browsing through 100-row pages. SQL applies
  search, filtering, and sorting before paging; selection and unsaved inspector edits survive
  page changes.
- Explicit receive-only serial sessions with current-port selection, pre-open warning, no
  transmit API, bounded in-memory output, and no serial-output persistence.
- Optional native desktop notifications for inventory changes; notification opt-in defaults
  off. Messages require tray support, exclude simulated scans, and are rate-limited.

## Verification

- Final `./scripts/check.sh` and standalone `QT_QPA_PLATFORM=offscreen uv run pytest`:
  **122 tests passed** each.
  `uv run ruff check .`, `uv run ruff format --check .`, `uv lock --check`, and `uv build`
  also passed. The wheel contains Alembic migrations through `0004_interface`; an isolated
  extracted-wheel smoke test verified fresh initialization and a v0.3 upgrade preserving
  a fixture setting.
- PySerial 3.5 was selected for portable passive port enumeration and explicit receive-only
  sessions; it supports macOS, Windows, Linux, and Python 3.12 under BSD-3-Clause. Its latest
  stable release is old, so maintainership/update activity is a dependency risk to monitor.
- The v0.4.0 acceptance matrix and remaining hardware limitations are recorded in the
  [0.4.0 implementation report](docs/development/MILESTONE_0.4_IMPLEMENTATION_REPORT.md).
- Chronicle workload measurements for 100/1,000/10,000 lines, one record with 1,000 revisions,
  and filtering 50,000 audit events remain in the
  [0.3.0 implementation report](docs/development/MILESTONE_0.3_IMPLEMENTATION_REPORT.md).
- These are local macOS results only. Windows and Linux CI have not been run as part of this
  local verification.
- Synthetic receive-only tests verify that bytes are read and ports close without any writes.
  No physical serial port has been opened; native notification delivery has not been manually
  checked outside the offscreen Qt test environment.

Manual visual review across themes/display scales, native screen-reader output, and
assistive-technology user testing remain outstanding. Do not treat this status as a WCAG
conformance claim.

## Launch

```sh
uv run scarab
```

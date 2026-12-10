# Current status

## Milestone

**SCARAB 0.3.0 CHRONICLE** — final local acceptance audit and quality gate completed.
Keyboard coverage, cross-platform, visual, and assistive-technology verification remain open; see
[`ROADMAP.md`](ROADMAP.md) and the
[0.3.0 implementation report](docs/development/MILESTONE_0.3_IMPLEMENTATION_REPORT.md).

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

## Verification

- `./scripts/check.sh` and standalone offscreen `uv run pytest`: **75 tests passed** each.
  Standalone Ruff lint and format, `uv lock --check`, and `uv build` also passed.
- The acceptance matrix and measurements for 100/1,000/10,000 lines, one record with 1,000
  revisions, and filtering 50,000 audit events are recorded in the
  [0.3.0 implementation report](docs/development/MILESTONE_0.3_IMPLEMENTATION_REPORT.md).
- These are local macOS results only. Windows and Linux CI have not been run as part of this
  local verification.

Manual visual review across themes/display scales, native screen-reader output, and
assistive-technology user testing remain outstanding. Do not treat this status as a WCAG
conformance claim.

## Launch

```sh
uv run scarab
```

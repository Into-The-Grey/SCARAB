# Current status

## Milestone

**SCARAB 0.2.0 repository** — local implementation and automated verification are complete.
Cross-platform, visual, and assistive-technology verification remain open; see
[`ROADMAP.md`](ROADMAP.md) and the [implementation report](docs/development/MILESTONE_0.2_IMPLEMENTATION_REPORT.md).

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

## Verification

- See the 0.2.0 [implementation report](docs/development/MILESTONE_0.2_IMPLEMENTATION_REPORT.md)
  for the executed quality gate, package build, startup/migration smoke test, and measured
  performance at 100, 1,000, and 10,000 records.
- These are local macOS results only. Windows and Linux CI have not been run as part of this
  local verification.

Manual visual review across themes/display scales, native screen-reader output, and
assistive-technology user testing remain outstanding. Do not treat this status as a WCAG
conformance claim.

## Launch

```sh
uv run scarab
```

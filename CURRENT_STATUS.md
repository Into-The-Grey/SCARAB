# Current status

## Milestone

**SCARAB 0.1.0 foundation** — implementation and local automated checks are complete.
Cross-platform, visual, and assistive-technology verification remain open; see
[`ROADMAP.md`](ROADMAP.md) and the [implementation report](docs/development/MILESTONE_0.1_IMPLEMENTATION_REPORT.md).

## Delivered

- Local-first PySide6 desktop shell with nine navigable workspaces and persistent preferences.
- SQLite persistence, SQLAlchemy models, Alembic migration, seeded categories and risk metadata.
- Four Carbon-inspired themes, semantic color tokens, spacing/type scales, bundled fonts/icons,
  and reusable Qt components.
- Visible search labels, searchable result/no-results states, and a clear-search action.
- Explicit local-only and non-executable/non-deployable boundaries for restricted research.
- Automated tests, cross-platform CI configuration, developer/security/design documentation.

## Verification on this macOS host

- `./scripts/check.sh`: Ruff lint/format checks passed; 21 tests passed.
- `uv build`: source archive and wheel built successfully.
- Packaged wheel contains 17 resource files; design component manifest parses as valid JSON.
- Offscreen application startup/migration smoke test returned exit status 0 using an isolated
  temporary home directory and a patched Qt event-loop exit.
- Contrast tests exercise critical text and non-text pairs across all four themes; see the
  implementation report for measured ratios.

Windows/Linux CI has not been run locally. A sustained interactive session, manual visual
review across themes/display scales, screen-reader output, and assistive-technology user
testing have not been verified. Do not treat this status as a WCAG conformance claim.

## Launch

```sh
uv run scarab
```

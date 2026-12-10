# SCARAB Milestone 0.1 implementation report

## Outcome

The local-first 0.1.0 desktop foundation is implemented. Its scope is the application shell,
local persistence, classification metadata, and interface architecture. Script editing,
compilation, operational payload generation, hardware communication, and firmware deployment
remain out of scope.

## Delivered

- Python 3.12+ / PySide6 desktop app with nine workspaces, persistent settings/window state,
  application status, navigation, and explicit empty states.
- SQLite, SQLAlchemy, Alembic schema migration, seeded category/risk definitions, and audit
  events. The database is stored in the platform-specific application-data directory.
- Four Carbon-inspired themes, centralized semantic color tokens, productive spacing and type
  scales, bundled IBM Plex assets, themed SVG icons, and reusable Qt widgets.
- Library search with visible labels, result count, plain-text no-results messaging, and a
  clear-search action.
- Read-only categories and classification metadata. Restricted research remains
  documentation-only, non-executable, and non-deployable.
- Unit/integration/UI tests, a local quality-check script, macOS/Windows/Linux CI configuration,
  and development, architecture, safety, and design documentation.

## Validation evidence

Executed on macOS with Python 3.12.16, PySide6/Qt 6.12.1, and pytest 9.2.0:

| Check | Result |
|---|---|
| `./scripts/check.sh` | Passed Ruff lint and format checks; **21 tests passed**. |
| `uv build` | Built `scarab-0.1.0.tar.gz` and `scarab-0.1.0-py3-none-any.whl`. |
| Wheel resources | **17** bundled resource files verified in the wheel. |
| Component manifest | `docs/design/component-manifest.json` parses as valid JSON. |
| Startup smoke test | `scarab.app.main()` returned **0** with Qt offscreen, an isolated temporary home, and a patched event-loop exit. This verifies initialization/window construction and migration, not a sustained interactive session. |

### WCAG contrast measurements

An independent accessibility review identified low-contrast placeholder text, table boundaries,
the Gray 90 selected-navigation indicator, and warning-label text. The relevant shared theme
tokens/styles were corrected. A local Python check using the WCAG sRGB relative-luminance
contrast formula measured the following **after** the changes. The test suite also asserts
these text pairs are at least 4.5:1 and UI pairs at least 3:1 in every theme.
The measurements used `uv run python` with Python 3.12.16 on opaque `#RRGGBB` token pairs
(no alpha compositing); the independent auditor also ran `uxg contrast`, but its CLI version
was not available. Its browser-check setup reported Playwright and axe-core missing.

| Pair | White | Gray 10 | Gray 90 | Gray 100 | Threshold |
|---|---:|---:|---:|---:|---:|
| Placeholder text / field | 7.10:1 | 7.81:1 | 6.76:1 | 8.86:1 | 4.5:1 |
| Strong table boundary / layer 01 | 3.02:1 | 3.32:1 | 3.48:1 | 4.56:1 | 3:1 |
| Focus / selected background | 3.79:1 | 3.79:1 | 7.81:1 | 11.55:1 | 3:1 |
| Warning-label text / warning surface | 10.75:1 | 10.75:1 | 10.75:1 | 10.75:1 | 4.5:1 |

**Accessibility verdict: Not determined.** The known token-pair failures above were corrected
and remeasured, but the complete native UI has not been verified against every WCAG criterion.
The accessibility auditor could not exercise the Qt application in its own runtime; the local
offscreen test suite did run successfully. Browser axe checks are not a substitute for native
Qt checks, and its Playwright/axe dependencies were unavailable.

## Files and documentation

Key implementation files include:

- App and UI: `src/scarab/app.py`, `src/scarab/ui/main_window.py`,
  `src/scarab/ui/views.py`, and `src/scarab/ui/components.py`.
- Theme system: `src/scarab/ui/themes/tokens.py`, `theme_manager.py`, `spacing.py`,
  `typography.py`, and `icon_manager.py`.
- Persistence: `src/scarab/database/`, `src/scarab/models/`, `migrations/`, and
  `alembic.ini`.
- Verification: `tests/`, `scripts/check.sh`, and `.github/workflows/`.
- Project guidance and state: `README.md`, `ROADMAP.md`, `CURRENT_STATUS.md`,
  [`DESIGN.md`](../../DESIGN.md), [`llms.txt`](../../llms.txt), and
  [`component-manifest.json`](../design/component-manifest.json).

Architecture decisions are recorded in [`DECISION_REGISTER.md`](../decisions/DECISION_REGISTER.md),
including the use of Python token mappings as the single source because Qt is the only UI platform.

The repository had no tracked baseline before implementation. As a result, project files are
currently untracked in Git; no files were staged or committed.

## Remaining work and limitations

- Run CI on Windows and Linux; only the local macOS host was validated here.
- Manually review the running UI in all four themes and supported display scales.
- Verify keyboard order/focus, native accessibility names/roles/states, and screen-reader output
  on macOS, Windows, and Linux.
- Test at applicable OS zoom/display-scaling settings and with people who use assistive
  technologies. These checks are not replaced by token-level contrast tests.
- Continue to exclude script authoring/execution, device control, payload generation, and
  firmware deployment from 0.1.0.

## Run locally

```sh
uv sync --extra dev
uv run scarab
```

Run the quality gate with `./scripts/check.sh`.

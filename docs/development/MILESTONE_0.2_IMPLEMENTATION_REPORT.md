# SCARAB Milestone 0.2.0 implementation report

## 1. Executive summary

SCARAB 0.2.0 implements a local-first Arduino script repository with a native Qt source
editor and a separate documentation-only Research Vault. The existing v0.1 database is
preserved through an additive Alembic migration. Imported source remains unreviewed and
inert; the application does not compile, execute, upload, or deploy scripts.

## 2. Implementation outcome

The requested repository, editor, revision, draft recovery, template, import/export,
settings, audit, and research-separation workflows are implemented. The version is 0.2.0.
No commit, tag, push, merge, or publication was performed.

## 3. Features delivered

- Script CRUD, duplication, favorites, category and tag management, multi-select category/tag
  organization, archive, Trash, restore, and explicitly confirmed permanent deletion.
- Search across ordinary record metadata and source, FTS5 where available, safe fallback
  search, combined filters, sorting, and persisted table/navigator/inspector preferences.
- Native `QPlainTextEdit` Arduino/C++ editor with line numbers, semantic syntax highlighting,
  find/replace, indentation preferences, bracket/current-line highlighting, wrapping,
  whitespace display, cursor position, and go-to-line.
- Multiple tabs, session and cursor/scroll restoration, unsaved-change prompts, autosaved
  drafts, conflict-aware recovery, revision preview/comparison, and restore-as-new-revision.
- Six benign Arduino templates and three documentation templates. Template expected behavior
  and required-library guidance are retained in the created script description.
- UTF-8/size-checked `.ino` import and export, duplicate-name handling, filename sanitation,
  overwrite confirmation, and Markdown/JSON research documentation export.
- Separate research persistence and search; restricted records have no executable source
  field and cannot be opened in the source editor or exported as `.ino`.
- Persistent editor preferences, local audit events, and four-theme Carbon integration.

## 4. Architecture and database changes

Migration `0002_repository` adds scripts, tags, tag associations, immutable revisions,
separate drafts, documentation-only research records, indexes, and search tables. Catalog
operations are transaction-scoped and parameterized. Application-service policies and
SQLite triggers both reject restricted script rows. Research search includes documentation
fields only.

The editor uses Qt-native controls and the existing Carbon semantic token system. No editor
framework or runtime dependency was added. Architectural choices and the template metadata
representation are recorded in [DECISION_REGISTER.md](../decisions/DECISION_REGISTER.md).

## 5. Migration and startup verification

- Migration tests create the v0.1 foundation and upgrade it to `0002_repository`.
- An isolated offscreen application-startup smoke test returned exit code 0, migrated to
  `0002_repository`, and recorded one `application-started` audit event.
- The smoke test used a temporary database; the user's normal application database was not
  opened or modified.

## 6. Performance measurements

Measured on macOS with Python 3.12.16, SQLite 3.55.0, PySide6/Qt 6.12.1, and synthetic
benign records in a disposable SQLite database. A temporary Python harness generated records
through `CatalogService`. Search and open/fetch values are medians of five calls; theme
switching is the median of eight theme changes with Qt events processed. The save and list
query are single measurements. Main-window construction creates all workspaces, including
the populated library.

| Records | Main-window construction | FTS search | Catalog record fetch | Changed metadata save | Full list query | `ScriptTableModel.set_records` | Theme switch |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 217.72 ms | 0.54 ms | 0.35 ms | 2.21 ms | 2.08 ms | 0.24 ms | 128.91 ms |
| 1,000 | 309.73 ms | 0.57 ms | 0.37 ms | 2.16 ms | 13.85 ms | 0.01 ms | 144.66 ms |
| 10,000 | 2,917.13 ms | 0.70 ms | 0.34 ms | 4.68 ms | 310.14 ms | 0.01 ms | 144.91 ms |

Fresh-database initialization, including migrations and seed data, took 30.72 ms in one
measurement. Model population reports only the Qt model reset/set operation; it does not
include a rendered frame or human interaction. Record opening measures the catalog fetch
used by the editor rather than a full interactive typing workflow. Main-window construction
is a startup proxy, not a measurement of operating-system process launch. The 10,000-record
window construction and list-query times are the main scaling costs observed; no explicit
performance threshold was specified.

## 7. Automated test results

Executed `./scripts/check.sh` on macOS with Python 3.12.16, pytest 9.2.0, Ruff, and Qt
offscreen:

- Ruff lint: passed.
- Ruff format check: passed; 80 files already formatted.
- Pytest: **47 passed** in 3.95 seconds.
- Baseline v0.1.0 report: 21 tests passed; the current suite has 26 additional tests.
- `uv lock --check`: passed.
- `uv build`: built `scarab-0.2.0.tar.gz` and
  `scarab-0.2.0-py3-none-any.whl`.
- Wheel verification: version metadata is 0.2.0; 17 resource files are bundled; required
  application, font, and icon resources are present.
- Component manifest JSON validation: passed.
- `git check-ignore`: both generated `dist/` packages are ignored.

## 8. Files created

- `migrations/versions/0002_repository.py`
- `src/scarab/models/catalog.py`, `src/scarab/models/research.py`
- `src/scarab/services/__init__.py`, `catalog.py`, `fileio.py`, `templates.py`
- `src/scarab/ui/editor.py`, `editor_workspace.py`, `library.py`, `research.py`
- `tests/integration/test_fileio_and_templates.py`, `test_migrations.py`, `test_repository.py`
- `tests/ui/test_editor.py`, `test_editor_workspace.py`, `test_repository_pages.py`
- `docs/architecture/EDITOR_ARCHITECTURE.md`, `REPOSITORY_ARCHITECTURE.md`
- `docs/design/EDITOR_DESIGN.md`, `SYNTAX_HIGHLIGHTING.md`
- `docs/security/RESEARCH_RECORD_BOUNDARIES.md`
- This report.

## 9. Files modified

- Project metadata and guidance: `pyproject.toml`, `uv.lock`, `README.md`, `CHANGELOG.md`,
  `CONTRIBUTING.md`, `CURRENT_STATUS.md`, `ROADMAP.md`, `DESIGN.md`, `SECURITY.md`,
  `llms.txt`.
- Existing architecture/design/security docs: `docs/architecture/APPLICATION_ARCHITECTURE.md`,
  `DATABASE_ARCHITECTURE.md`, `docs/decisions/DECISION_REGISTER.md`,
  `docs/design/COMPONENT_LIBRARY.md`, `DESIGN_SYSTEM.md`, `component-manifest.json`,
  `docs/development/TESTING_GUIDE.md`, `docs/security/RISK_CLASSIFICATION.md`.
- Application integration: `src/scarab/__init__.py`, `src/scarab/models/__init__.py`,
  `src/scarab/models/entities.py`, `src/scarab/ui/main_window.py`, `src/scarab/ui/views.py`.
- Existing tests: `tests/integration/test_database.py`, `tests/ui/test_navigation.py`.

## 10. Dependencies and Git state

No runtime or development dependencies were added. `pyproject.toml` and `uv.lock` carry the
0.2.0 project version. Work remains on `feature/v0.2.0-repository`; implementation and
documentation changes are uncommitted. No version tag or commit was created. Build artifacts
are ignored under `dist/`.

## 11. Security and accessibility verification

Automated tests verify restricted row rejection at the service and SQLite layers, separate
research persistence/search, absence of research source fields, and source-export policy.
Imported source is marked unreviewed, is size/encoding checked, and has no execution path.
These checks do not prove safety against direct local database modification.

Accessibility improvements use native Qt controls, visible labels, accessible names,
readable status text, semantic theme tokens, and read-only revision snapshots. No complete
WCAG conformance claim is made. Contrast/token tests exist, but this milestone did not
include a native screen-reader audit or human assistive-technology testing.

## 12. Known issues and outstanding verification

- Windows and Linux CI have not been run locally.
- Manual visual review across all four themes and supported display scales remains open.
- Native screen-reader output, complete keyboard/focus order, high-DPI behavior, and
  assistive-technology user testing remain open.
- Main-window construction at 10,000 records was about 2.9 seconds; investigate further if
  larger libraries or a stricter startup target are required.
- Syntax highlighting covers common Arduino/C++ constructs and is not a full language parser.

## 13. Decisions, deviations, and deferred functionality

- Built-in template definitions retain supported board, required-library, classification,
  and expected-behavior metadata. The created record copies expected behavior and
  required-library guidance into its description because those are not standalone script
  record columns.
- Basic two-revision text comparison is included; branching, merging, and advanced revision
  workflows remain deferred to v0.3.0 — CHRONICLE.
- Compilation, script execution, USB/device control, firmware flashing/deployment, network
  sync, and operational attack payload generation remain out of scope.
- Bulk package import, encrypted backups, and full database portability remain deferred.

## 14. Launch commands

```sh
uv sync --extra dev
uv run scarab
```

Equivalent module command:

```sh
uv run python -m scarab
```

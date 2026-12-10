# SCARAB Milestone 0.3.0 — CHRONICLE implementation report

## 1. Outcome

SCARAB 0.3.0 adds local revision provenance, immutable historical snapshots, comparison,
user-managed history references, integrity verification, and audit exploration. The
implementation remains local-first and preserves the strict separation between executable
script records and documentation-only research. No commit, tag, push, or merge was performed.

## 2. Features delivered

- Additive `0003_chronicle` migration for revision provenance, checksums, research revisions,
  checkpoint/bookmark/annotation/title references, audit fields, and SQLite immutability
  triggers.
- Revision comparison with line and character changes, text and metadata comparison, EOF and
  line-ending reporting, inline/side-by-side layouts, context controls, search, and difference
  navigation.
- Chronicle history dialog available from selected script and research records and through
  Ctrl+Shift+H / Meta+Shift+H.
- Read-only snapshots, filterable timelines, revision titles, checkpoint create/edit/delete,
  bookmarks and notes, searchable annotations, and restore-as-new-revision.
- Optional script metadata restore; the current risk classification and review status remain
  unchanged. Research restore is documentation-only and preserves those restrictions.
- Read-only integrity verification for database structure, references, revision sequences,
  and available hashes. The verification itself writes only start and end/cancellation audit
  events.
- Paginated, filterable Audit Logs workspace with local event details and sanitized current-page
  JSON export.
- Persisted Chronicle comparison and retention-preview settings, Carbon semantic change
  tokens, and structured metadata on newly created template records.
- A repository-wide integrity check from the Chronicle Integrity tab, with drill-down,
  cancellation, and sanitized copy/export controls; retention previews with snapshot
  payload estimates and no deletion action.

## 3. Architecture and data boundaries

Migration `0003_chronicle` adds immutable `research_revisions` containing metadata snapshots
only. Script and research snapshot references are separate; titles, checkpoints, bookmarks,
and annotations do not update snapshot columns. New revisions receive predecessor/provenance
metadata and SHA-256 checksums. Existing script revisions retain legacy status and unknown
metadata checksums instead of being reported as newly verified.

The Chronicle implementation does not add a source execution, compilation, upload, hardware,
or network path. Restoring content creates a new revision. Diagnostic JSON omits record IDs,
revision IDs, and event details; the on-screen audit inspector remains local and can show the
stored details.

See the [Chronicle architecture](../architecture/CHRONICLE_ARCHITECTURE.md), the
[database architecture](../architecture/DATABASE_ARCHITECTURE.md), and
[decision register](../decisions/DECISION_REGISTER.md) (ADR-017 through ADR-022).

## 4. Migration and startup verification

- Migration tests cover upgrade from the prior schema, legacy history handling, and downgrade
  behavior with the existing SQLite restriction triggers.
- Database initialization and navigation tests run against disposable temporary databases;
  the application shell constructs the Audit Logs and Settings workspaces successfully.
- The user's normal application database was not opened or modified.

## 5. Performance measurements

Measured on the local macOS host with Python 3.12.16 and SQLite 3.55.0 in a disposable
file-backed database. Synthetic records were loaded with three immutable revisions per script
and one audit event per script. Revision listing, a 100-row audit page, and one-record timeline
queries report medians of five calls. Full integrity verification was measured once at each
scale. The dataset was created directly through SQLAlchemy models to isolate query and
verification costs from UI rendering and record-creation overhead.

| Scripts | Script revisions | Audit events | Revision list median | 100-event page median | One-record timeline median | Full integrity check |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 300 | 100 | 0.125 ms | 0.389 ms | 0.316 ms | 13.530 ms |
| 1,000 | 3,000 | 1,000 | 0.129 ms | 0.394 ms | 0.355 ms | 95.929 ms |
| 10,000 | 30,000 | 10,000 | 0.129 ms | 0.369 ms | 0.918 ms | 897.941 ms |

In this pre-audit baseline, integrity verification returned `verified` at all three scales. Each report contained two
successful structural checks (SQLite integrity and foreign-key integrity); these are findings
in the report format, not failures. These synthetic query timings do not measure disk contention,
interactive rendering, or performance on another operating system.

### Final acceptance workloads

Disposable local SQLite data on macOS, Python 3.12.16 and Qt 6.12.1; each entry is the
median of five measured calls after one warm-up. Comparison fixtures used distinct lines
and three replacements; line totals and modified/unchanged counts were asserted.

| Workload | Measurement | Median |
| --- | --- | ---: |
| 100 lines | Diff computation / offscreen side-by-side comparison and model population | 0.26 / 4.44 ms |
| 1,000 lines | Diff computation / offscreen side-by-side comparison and model population | 1.95 / 14.86 ms |
| 10,000 lines | Diff computation / offscreen side-by-side comparison and model population | 18.76 / 119.24 ms |
| One documentation record, 1,000 stored revisions | History listing / offscreen Chronicle dialog construction | 2.94 / 91.92 ms |
| 50,000 synthetic audit events | Combined text, category, severity, and result filters; count and first 100 rows | 12.67 ms |

The history measurement asserted all 1,000 rows and boundary revision numbers. The audit
measurement asserted 1,000 matches, the 100-row page, and expected details. The comparison
UI measurement includes calculation and event processing, not native painting latency.
The original specification identifies workloads, not numeric pass/fail thresholds.

## 6. Automated verification

Final acceptance rerun on macOS:

- `./scripts/check.sh`: passed; Ruff lint and formatting passed (**93 files**), and
  **75 tests passed** in 5.88 seconds.
- `QT_QPA_PLATFORM=offscreen uv run pytest`: **75 tests passed** in 5.65 seconds.
- `uv run ruff check .` and `uv run ruff format --check .`: both passed.
- `uv lock --check`: passed.
- `uv build`: produced `scarab-0.3.0.tar.gz` and
  `scarab-0.3.0-py3-none-any.whl`.
- Final wheel inspection confirmed package version 0.3.0 and inclusion of the Chronicle UI,
  audit, and integrity modules. The component-manifest JSON parsed successfully in the
  pre-audit gate.
- Generated `dist/` packages are ignored by Git.

### Acceptance matrix

Statuses are based on inspection and verification against the original CHRONICLE specification.

| Requirement | Status | Evidence and scope |
| --- | --- | --- |
| Structured template boards, libraries, and expected behavior | Implemented and verified | New template records and initial snapshots persist structured values. The template integration test checks boards and behavior and the shipped templates' empty library lists. Existing descriptions and legacy records are preserved. |
| Non-destructive retention preview | Implemented and verified | Defaults to keep all; optional keep-latest preview lists older unprotected candidates and estimates UTF-8 payload sizes. The integration test checks candidate IDs, retained references, and no repository writes. There is no apply action. |
| Repository integrity dashboard and controls | Implemented and verified | Chronicle displays repository counts, elapsed time, check results and findings. Qt exercises run/cancel/export, sanitized copy, and opening affected documentation history without restore. A record is needed to reach the tab. |
| Search-index consistency | Implemented and verified | Compares both FTS row sets to catalog projections. Integration tests exercise equal-count drift and confirm findings do not trigger repair. Missing optional FTS is pending, not a failure; on-disk posting lists are not independently verified. |
| Integrity-check cancellation | Implemented and verified | Qt activates Cancel with the keyboard during a running worker; the service reports pending and logs cancellation. Cancellation is cooperative and does not interrupt an in-flight SQLite statement. |
| Comparison performance: 100, 1,000 and 10,000 lines | Implemented and verified | Timed and checked all three fixture sizes for the diff service and offscreen side-by-side model. No threshold or repetitive-input guarantee is inferred. |
| Revision-history performance: one record, 1,000 revisions | Implemented and verified | Measured listing and offscreen dialog construction for one documentation record; verified all 1,000 rows. A separate large script fixture was not timed. |
| Audit filtering performance: 50,000 events | Implemented and verified | Timed combined filters, match count, and the first page; asserted 1,000 matches and 100 returned rows. |
| Live comparison theme switching | Implemented and verified | Open view updates in White, Gray 10, Gray 90, and Gray 100; the Qt test asserts the changed semantic background and checks that markers remain present. Native visual review is separate. |
| Accurate change statistics | Implemented and verified | Unit tests cover directional counts, Unicode, whitespace, empty lines, mixed terminators and final newline. Each paired replacement counts once as modified; surplus lines count as added or removed. Character and UTF-8 byte totals are raw; line matching follows the selected ignore options. Metadata field changes are listed separately. |
| Keyboard accessibility and non-color indicators | Partially implemented | Qt verifies a keyboard-activated difference control and cancellation, accessible marker text, and inline `+`/`-` indicators. F7/Shift+F7 and Find are wired, but not all original shortcut assignments exist. Full focus order, keyboard-only walkthrough, contrast, screen-reader and assistive-technology checks are outstanding. |
| Classification and restricted-research safeguards | Implemented and verified | Tests cover service/database rejection in the script catalog, metadata-only research history/search/export, and retention of current classification and review status on restore. No source execution, hardware, compilation or deployment path was added. |

## 7. Files created

- `migrations/versions/0003_chronicle.py`
- `src/scarab/models/chronicle.py`
- `src/scarab/services/audit.py`, `chronicle.py`, `comparison.py`, and `integrity.py`
- `src/scarab/ui/chronicle.py`
- `tests/integration/test_chronicle.py`, `tests/integration/test_integrity_audit.py`,
  `tests/unit/test_comparison.py`, and `tests/ui/test_chronicle_workspace.py`
- `docs/architecture/CHRONICLE_ARCHITECTURE.md`
- This report.

## 8. Existing files modified

- **Persistence and services:** `migrations/env.py`, `src/scarab/database/manager.py`,
  `src/scarab/models/__init__.py`, `catalog.py`, `entities.py`, `research.py`,
  `src/scarab/services/catalog.py`, `fileio.py`, and `templates.py`.
- **Application UI:** `src/scarab/ui/editor_workspace.py`, `library.py`, `main_window.py`,
  `research.py`, `views.py`, `themes/theme_manager.py`, and `themes/tokens.py`.
- **Tests and project metadata:** `tests/integration/test_database.py`,
  `tests/integration/test_fileio_and_templates.py`, `tests/integration/test_migrations.py`,
  `pyproject.toml`, `uv.lock`, and
  `src/scarab/__init__.py`.
- **Documentation and design metadata:** `README.md`, `CHANGELOG.md`, `CURRENT_STATUS.md`,
  `ROADMAP.md`, `docs/architecture/APPLICATION_ARCHITECTURE.md`,
  `DATABASE_ARCHITECTURE.md`, `REPOSITORY_ARCHITECTURE.md`,
  `docs/decisions/DECISION_REGISTER.md`, `docs/design/COMPONENT_LIBRARY.md`,
  `docs/design/component-manifest.json`, and `docs/development/TESTING_GUIDE.md`.

## 9. Remaining work and limitations

- Windows and Linux CI were not run locally.
- Manual visual review across themes and display scales, full keyboard traversal and remaining
  shortcuts, contrast verification for the comparison/workspace changes, native screen-reader
  output, and assistive-technology user testing remain open. No WCAG conformance claim is made.
- Diff computation and model population remain synchronous. Heavily repetitive documents,
  separate inline rendering, mixed large metadata fixtures, timed theme switching, native
  painting, and peak memory were not benchmarked. History eagerly populates the selected
  record's rows; search verification holds the index row set in memory.
- Integrity reports are scoped to the open dialog; a persistent last-report cache and a
  repository-only entry when no records exist were not added. In-flight database statements
  and reference/draft scans can delay cooperative cancellation.
- Retention sizes estimate uncompressed snapshot payload, not SQLite file size or reclaimable
  disk space. Retention deletion, archival, and database repair remain explicitly deferred.
- The explicitly confirmed research-record deletion flow now removes dependent snapshots
  newest-first within its existing transaction so immutable provenance is never rewritten.
  That flow is separate from retention previews.
- Revision branching, merging, and distributed synchronization remain deferred.
- Integrity checks report issues but intentionally do not repair repository data.

## 10. Git state

Work remains uncommitted on `feature/v0.3.0-chronicle`. No commit, tag, push, or merge was
created.

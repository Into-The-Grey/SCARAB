# Roadmap

## 0.4.0 — INTERFACE hardware inventory and diagnostics

- [x] Verify the clean, merged, tagged v0.3.0 baseline; create
  `feature/v0.4.0-interface`; run baseline tests.
- [x] Add an additive `0004_interface` migration, hardware inventory/event/diagnostic models,
  validated hardware observations, and a protected HiLetgo Beetle ATmega32U4 reference profile.
- [x] Implement passive macOS/Linux/Windows USB adapters, PySerial port enumeration, conservative
  identity-confidence explanations, and simulated discovery tests.
- [x] Implement cancellable background connection monitoring, simulated discovery, and
  persisted event/audit history.
- [x] Implement metadata-only diagnostics and explicit, confirmed receive-only serial
  observation with bounded transient output.
- [x] Implement inventory/profile controls, Hardware workspace, opt-in discovery settings,
  future-only history privacy control, optional desktop notifications, and troubleshooting
  guidance.
- [x] Remove inventory/history presentation caps with filtered, sorted pages and preserve
  selection and inspector drafts across pages.
- [x] Run the local quality gates and record synthetic paging, discovery, responsiveness,
  theme, buffer, cancellation, and shutdown results in the
  [INTERFACE acceptance report](docs/development/MILESTONE_0.4_IMPLEMENTATION_REPORT.md).
- [ ] Resolve or explicitly accept the remaining original-spec software gaps in that report.
- [ ] Complete owner physical verification, native notifications/accessibility, and
  Windows/Linux runtime verification separately before release approval.

## 0.3.0 — CHRONICLE history, comparison, and audit

- [x] Add provenance, immutable checksummed script history, documentation-only research
  revisions, and additive migration coverage.
- [x] Add text/metadata comparison, snapshots, revision titles, checkpoints, bookmarks,
  annotations, filtered timelines, and restore-as-new-revision safeguards.
- [x] Add read-only integrity verification and a paginated, filterable audit explorer with
  sanitized JSON export.
- [x] Integrate Chronicle into script and Research Vault workflows, add keyboard access and
  persisted comparison settings, and document architecture and results.
- [x] Run the local quality gate, lockfile check, package build, and measured 100/1,000/10,000
  record/revision/audit workloads.
- [x] Audit the original milestone requirements; verify structured template metadata,
  non-destructive retention estimates, dashboard controls and cancellation, search-index
  consistency, live comparison themes, and the requested acceptance workloads.
- [ ] Run CI on Windows and Linux and perform manual visual, keyboard, screen-reader, and
  assistive-technology verification; review remaining original shortcut assignments.

## 0.2.0 — Repository and native editor

- [x] Add persistent ordinary script records, tags, revisions, drafts, and separate research
  documentation with migration and application-service restrictions.
- [x] Add model/view library browsing, combined filters, favorites, bulk organization,
  archival, Trash, restoration, and explicit permanent-deletion confirmation.
- [x] Add the native Qt source editor, tabs, settings, autosave recovery, revision preview,
  comparison, and restoration as a new revision.
- [x] Add benign Arduino and documentation templates plus local UTF-8 import/export.
- [x] Add focused repository/editor tests and measure key operations at 100, 1,000, and 10,000
  records; results are in the [0.2.0 implementation report](docs/development/MILESTONE_0.2_IMPLEMENTATION_REPORT.md).
- [ ] Run CI on Windows and Linux; current implementation checks run on the local macOS host.
- [ ] Complete manual visual review across all themes and supported display scales.
- [ ] Complete manual screen-reader, keyboard, and native accessibility verification.

## 0.1.0 — Foundation and interface architecture

- [x] Establish the local-first Qt application, SQLite migrations, settings, categories, and risks.
- [x] Add the initial Carbon-inspired theme system, navigation, empty states, and audit view.
- [x] Add cross-platform development checks, CI, and technical documentation.
- [x] Centralize productive spacing and type sizes; add labeled, recoverable library search states.
- [x] Measure and correct theme placeholder, focus, warning-label, and table-boundary contrast.
- [ ] Verify on Windows and Linux; current implementation checks run on the local macOS host.
- [ ] Complete a manual visual review across all themes and supported display scales.
- [ ] Complete manual screen-reader and cross-platform keyboard verification.

## Future milestones (require owner approval)

- Advanced revision branching and merge workflows.
- Firmware deployment and any hardware-control capability.
- Compilation, device control, and any firmware-related capability only after a separate
  safety and authorization design review.

Restricted research remains documentation-only. No operational attack payload generation,
execution, or firmware deployment is planned.

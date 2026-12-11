# SCARAB Milestone 0.4.0 — INTERFACE implementation report

## 1. Outcome

The local-first hardware inventory and observation foundation is implemented on
`feature/v0.4.0-interface`. This report records the code and automated acceptance evidence
available on the local macOS host. The supplementary software corrections and synthetic audit
are separate from original-spec gaps, physical acceptance, and release approval. Native
notification review and Windows/Linux runtime verification remain open. The application version
remains 0.3.0.

No commit, merge, tag, or push was created.

## 2. Delivered

- Additive `0004_interface` migration for board profiles, inventory, connection events, and
  diagnostic sessions. Existing Chronicle and research data remain separate and preserved.
- A protected, informational HiLetgo Beetle ATmega32U4/Leonardo-compatible reference profile;
  board-specific identity remains unverified. Custom profiles can be created, edited, duplicated,
  and archived.
- Passive macOS, Linux, and Windows USB-device adapters, plus PySerial serial-port enumeration
  that does not open ports. Identity suggestions use descriptive evidence, not VID/PID alone.
- Cancellable background discovery; startup and recurring scans are opt-in. Simulated records
  are visibly labeled and cannot change physical inventory.
- SQL-paginated inventory and connection history with search, filters, stable ordering, and
  selection preserved by ID. The inventory inspector retains unsaved edits off-page. Profile
  assignment, favorites, archive/restore, and future-only history persistence remain available.
- Metadata-only diagnostics that inspect saved fields and never query the device.
- Explicitly selected and confirmed receive-only serial sessions. No serial write API exists;
  DTR/RTS are disabled before open where supported, received text is bounded and transient, and
  open/read failures are surfaced.
- Optional generic desktop notifications, off by default, plus in-app scan status and
  troubleshooting guidance.
- Packaged Alembic resources. An isolated import of the built wheel migrated a new database
  through `0004_interface`.

## 3. Safety and data boundaries

Discovery only enumerates local operating-system metadata. It does not open serial ports.
Receive-only sessions require a separate user action and confirmation because opening a port can
cause driver/device side effects, including a board reset. The receive path contains no write
operation; output is not written to inventory, audit events, or files. Its worker queue is
bounded to 64 chunks of up to 4,096 bytes and stops visibly if full; the UI retains at most
65,536 characters.

The user chooses a port from the latest successful non-simulated scan, and the viewer rechecks
eligibility after confirmation. SCARAB does not associate devices and ports from matching
VID/PID values. Mixed snapshots and cross-source key collisions roll back rather than altering
physical inventory. New connection events omit port names and locations; historical rows are
not rewritten. Hardware
models have no relationship to script execution or restricted research. No compilation,
transmission, HID control, firmware deployment, or remote device service was added.

## 4. Acceptance matrix

| Requirement | Status | Evidence and limitations |
| --- | --- | --- |
| Additive hardware schema and bundled-profile protection | Implemented and verified | Migration tests cover schema upgrades and model constraints. The built wheel contains `0001`–`0004`; an isolated installed-wheel startup reached schema `0004_interface`. Bundled profile update/delete protections are covered at service and SQLite layers. |
| ATmega32U4 reference and additional board profiles | Implemented and verified | Bundled reference and custom profile management are tested; the reference does not establish physical variant or pinout identity. |
| Passive USB discovery and serial-port enumeration | Implemented and verified | Linux sysfs parsing uses fixtures; macOS and Windows adapters use mocked command output; serial enumeration is mocked and omits serial-number descriptors. Native adapter behavior has not been run on macOS, Windows, or Linux hardware. |
| Evidence-based identity suggestions | Implemented and verified | Unit tests confirm descriptor-based suggestions and reject VID/PID-only identity claims. Suggestions do not auto-assign profiles. |
| Background monitoring, responsiveness, cancellation, and shutdown | Implemented and verified | Offscreen Qt tests cover successful scans, errors, one scan at a time, and keyboard cancellation while a simulated backend is blocked. The benchmark exercises active-window close. Cancellation cannot interrupt an in-flight OS call. |
| Simulation isolation | Implemented and verified | Physical inventory survives simulated absence and a colliding observation key; the collision test also verifies rollback of an earlier simulated write. Simulated ports cannot arm the viewer. |
| Inventory and history pagination | Implemented and verified | SQL filters and sorts before paging; UI tests traverse past the former ceilings, search history by associated device, and preserve selection and the unsaved inventory inspector. Live writes can shift offset pages. |
| Inventory and profile controls | Implemented and verified | Manual inventory, rename, notes, favorites, archive/restore, assignment, and custom profiles; bundled profile remains protected. Inventory edits save atomically without reassigning an unchanged profile. |
| Complete workspace layouts, metadata inspector, and history filters/details | Partially implemented | Inventory and history share one workspace with a profile dialog. Text, event-type, source and order controls exist; separate overview/connected/profile tabs, full device metadata and an event-details inspector with dedicated device/date filters are not implemented. |
| Hardware privacy and metadata sanitization | Implemented and verified | No persisted USB serial-number field; descriptor bounds, plain-text status, sanitized audit and diagnostics, and reduced new history metadata. Turning off event persistence does not delete older rows. |
| Hardware audit integration | Partially implemented | Inventory and profile actions use local sanitized audit metadata, and transitions have a dedicated history. The full original event/logging catalog is not implemented. |
| Granular privacy, logging, retention, and export settings | Not implemented | No history purge/retention UI, logging or export policies, or diagnostic export. Raw serial capture is deliberately not retained. |
| Read-only diagnostics | Implemented and verified | Tests confirm saved-metadata findings and persisted session summaries without device/port access. It does not perform electrical, firmware, or live-device tests. |
| Explicit receive-only serial viewer | Implemented and verified | A fake serial backend verifies reads, close/cancellation, DTR/RTS configuration, visible errors, and zero writes. No real serial port has been opened; physical device and driver effects remain unverified. |
| Serial data privacy and bounded output | Implemented and verified | No output persistence path exists; worker queue and UI text have fixed limits. Queue exhaustion stops with an error instead of silently dropping data. |
| Notification opt-in, capability detection, and throttling | Implemented and verified | Fake tray test covers unsupported messages, simulated suppression, generic count, throttling, and opt-out. |
| Native notification delivery and permission handling | Implemented but not verified | The platform handles native delivery; no permission prompt or live delivery was exercised. |
| Original per-event notification categories | Not implemented | One global opt-in and one aggregate change message, not independent event categories. |
| Troubleshooting and simulation scenarios | Partially implemented | Architecture guidance and visible recoverable errors exist. Synthetic backends exercise representative observations, failure and cancellation; the full contextual troubleshooting UI and original simulation catalog are absent. |
| Keyboard, labels, and non-color status communication | Partially implemented | Offscreen checks cover keyboard page transitions, scan cancellation, selected accessible names and visible textual status. Full focus order, native assistive technology, reflow, and display scaling are unverified. |
| Ten Carbon hardware semantic roles across four themes | Implemented and verified | Contrast assertions cover all hardware roles against hardware row surfaces in White, Gray 10, Gray 90 and Gray 100. Live Qt test checks representative rendered row colors without rebuilding the workspace. |
| IBM Plex typography and native visual review | Partially implemented | Bundled font registration is tested; native font rendering, theme and scaling review remain open. |
| Synthetic performance | Implemented and verified | See measurements below; no physical throughput or whole-process memory claims. |
| PySerial compatibility | Partially implemented | PySerial 3.5 is locked; fixture-backed enumeration and fake receive tests run locally. Native driver behavior and cross-platform runtimes remain unverified. |
| Existing v0.3 functionality, classification and restricted-research safeguards | Implemented and verified | Full existing classification, research separation, database, migration, and Chronicle tests pass. Hardware adds no source or Research Vault relationship. |
| Quality gates and packaging | Implemented and verified | All six local commands and the extracted-wheel migrations passed; native installer and release CI verification remain separate. |
| Physical-device and native cross-platform acceptance | Implemented but not verified | Software paths exist; owner checklist and native host runs are pending. |
| Compilation, transmission, device control, and deployment | Explicitly deferred | Outside this milestone and intentionally absent. |

### Accessibility scope

**WCAG 2.2 AA: Not determined.** The implementation team ran the native Qt checks; browser
axe and browser reflow tests do not represent this desktop UI.

| Criterion | Result | Scope |
| --- | --- | --- |
| 1.4.3 text contrast | Pass | Measured semantic hardware text/surface pairs across all four palettes (4.5:1 minimum). |
| 1.4.1 use of color | Pass | Audited hardware statuses retain text, including simulated state. |
| 2.1.1 keyboard and 4.1.2 name/role/value | Pass | Limited to tested paging, scan/cancel paths, and selected Qt control properties. |
| 1.4.10 reflow; 2.4.3 order; 2.4.7 / 2.4.11 visible, unobscured focus; native announcements | Not tested | Requires hands-on review, including screen reader and supported display scales. |

## 5. Automated verification

Final local macOS verification:

- `./scripts/check.sh`: passed; Ruff checks and formatting passed; **122 tests passed**.
- `QT_QPA_PLATFORM=offscreen uv run pytest`: **122 tests passed**.
- `uv run ruff check .`: passed.
- `uv run ruff format --check .`: passed.
- `uv lock --check`: passed.
- `uv build`: produced the 0.3.0 source distribution and wheel.
- Wheel inspection confirmed bundled Alembic configuration and migrations `0001_foundation`
  through `0004_interface`.
- From outside the checkout, an asserted import from the extracted wheel initialized a fresh
  database and upgraded a separate `0003_chronicle` database to `0004_interface`, retaining a
  fixture setting. The source-tree migration test separately checks catalog preservation.

The version remains 0.3.0; successful package construction is not a reason to imply milestone
release readiness while physical and cross-platform acceptance remain outstanding.

### Synthetic benchmark

Run `QT_QPA_PLATFORM=offscreen uv run python scripts/benchmark_hardware.py`. Measured on
macOS 27.3 arm64, Python 3.12.16, SQLite 3.55.0, and Qt 6.12.1. All fixtures were synthetic
and used temporary SQLite databases. Fixture seeding is outside the inventory/history
timings. Values are wall-clock **median / max, in ms**, after one warm-up and five samples.
The inventory filter selects connected rows by manufacturer; the lookup uses the inventory ID.
Table timings include offscreen population, not native paint. The theme timings apply the
application stylesheet, refresh the workspace and process Qt events, starting from a different
theme for each sample.

| Inventory / history fixture | First SQL page | Filter | Indexed lookup | Workspace initialization | Inventory table refresh |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 / 0 | 0.613 / 0.707 | 0.249 / 0.281 | 0.097 / 0.177 | 7.490 / 24.960 | 4.657 / 4.810 |
| 500 / 10,000 | 0.650 / 0.730 | 0.538 / 0.680 | 0.097 / 0.126 | 12.579 / 31.295 | 4.819 / 4.933 |
| 1,000 / 50,000 | 0.710 / 0.821 | 0.857 / 0.977 | 0.096 / 0.112 | 11.959 / 12.141 | 4.873 / 4.913 |

| Workload | Median / max (ms) |
| --- | ---: |
| Last history page, 10,000 events (query / query + table) | 8.272 / 8.376; 11.647 / 11.687 |
| Last history page, 50,000 events (query / query + table) | 40.713 / 51.141; 43.763 / 44.000 |
| Prebuilt discovery snapshot, 1 / 10 / 100 devices | 0.001 / 0.004; 0.001 / 0.002; 0.001 / 0.002 |
| Discovery + persist 1 / 10 / 100 new devices and transitions | 1.301 / 1.560; 4.952 / 6.202; 40.043 / 41.161 |
| Background scan with 100 ms simulated delay | 116.100 / 119.373 |
| Cancel request through worker join, with immediate backend release | 0.108 / 0.110 |
| Worker setup, start, cancel and join | 0.255 / 0.333 |
| Main window close during scan, with a scheduled 25 ms backend release | 29.702 / 31.323 |
| White / Gray 10 live theme switch | 625.179 / 769.778; 654.385 / 785.346 |
| Gray 90 / Gray 100 live theme switch | 625.105 / 872.511; 630.869 / 676.514 |

The final delayed discovery trial recorded 23 callbacks on a 5 ms Qt heartbeat; a separate
test exercised keyboard cancellation while the worker was blocked. Snapshot timing measures
an in-memory backend, not enumeration. Persistence trials add new devices and reconcile the
previous batch, so they are not isolated INSERT timings. Cancellation and close figures do
not bound the wait for a real platform call to return.

`tracemalloc` separately observed a **258.8 KiB** Python allocation peak filling the worker
queue (256 KiB payload) and **235.1 KiB** processing 64 synthetic control-byte chunks in the
viewer (65,536 retained characters). This excludes Qt native allocations, OS buffers and RSS;
it does not measure sustained serial throughput.

## 6. Architecture decisions and technical debt

- ADR-023 through ADR-031 record schema separation, PySerial use, opt-in discovery, explicit
  receive-only observation, metadata-only diagnostics, notification privacy, and wheel migration
  resources, paging, and source isolation.
- [PyPI](https://pypi.org/project/pyserial/) lists PySerial 3.5 (2020-11-23) as the latest stable
  release. The [release notes](https://github.com/pyserial/pyserial/releases) describe macOS
  Big Sur/Apple Silicon enumeration and Windows composite-device fixes. Low release cadence,
  newer runtime combinations, driver behavior, and permissions remain compatibility risks;
  no dependency change was needed.
- macOS and Windows subprocess adapters have mocked tests only; Linux tests use temporary sysfs
  fixtures. Platform permission behavior and timing need real-host verification.
- Serial-port open behavior can still toggle hardware/driver state despite DTR/RTS being set
  false before open. The pre-open warning and explicit confirmation remain required.
- Desktop notification delivery and permission handling need manual review on supported OSes.
- Deep offset pages get more expensive as history grows. The live theme switch took roughly
  0.6 seconds median offscreen; profile application-wide repolishing before setting a tighter
  latency target. Neither observation establishes native timings.
- Full manual keyboard traversal, screen-reader output, 400% zoom, display scaling, and
  accessibility-user testing remain outstanding. No WCAG conformance claim is made.
- Physical discovery throughput, sustained receive-stream performance and native memory use
  remain unmeasured.

## 7. Files changed

- **Persistence and discovery:** `migrations/versions/0004_interface.py`,
  `migrations/env.py`, `src/scarab/database/manager.py`,
  `src/scarab/models/hardware.py`, `src/scarab/models/__init__.py`,
  `src/scarab/hardware/`, and `src/scarab/services/hardware.py`.
- **Application UI:** `src/scarab/ui/hardware_runtime.py`,
  `src/scarab/ui/hardware_workspace.py`, `src/scarab/ui/main_window.py`, and
  `src/scarab/ui/views.py`.
- **Tests and packaging:** `tests/integration/test_database.py`,
  `tests/integration/test_migrations.py`, new hardware integration/unit/UI tests,
  `tests/ui/test_navigation.py`, `tests/unit/test_themes.py`,
  `scripts/benchmark_hardware.py`, `pyproject.toml`, and `uv.lock`.
- **Documentation:** `CHANGELOG.md`, `CURRENT_STATUS.md`, `ROADMAP.md`, this report,
  `docs/architecture/DATABASE_ARCHITECTURE.md`,
  `docs/architecture/HARDWARE_ARCHITECTURE.md`, and
  `docs/decisions/DECISION_REGISTER.md`.

## 8. Git state and remaining acceptance

Work remains uncommitted on `feature/v0.4.0-interface`. Review the original-spec gaps before
declaring software scope complete. Native macOS review and Windows/Linux runtime and release
verification remain separate. Version changes and publication require owner approval.

### Owner checklist — all pending

- [ ] With startup scanning and polling off, manually scan with a HiLetgo Beetle connected.
  Record OS/version and whether passive USB and serial-port metadata match OS observations;
  confirm the UI presents identification as uncertain.
- [ ] Unplug and reconnect the Beetle. Verify connected/disconnected transitions, duplicate
  suppression, and inventory persistence. If available, repeat passive enumeration with a
  second board or USB serial adapter.
- [ ] Verify metadata-only diagnostics, disable future-history persistence, and confirm old
  history remains while new transitions are no longer recorded.
- [ ] Verify opt-in notification delivery and the unavailable/denied case on supported hosts.
  Check keyboard-only traversal, screen reader, and all four themes at native display scales.
- [ ] Verify cancel and quit during a passive scan on each supported host. Record any delay,
  error or leaked worker.
- [ ] Optional owner-controlled receive-only test, separately authorized: verify the pre-open
  warning, stop/close behavior and error handling on a safe test setup. Opening a port may
  change DTR/RTS or reset a board; passive checklist steps do not require opening one.

No physical port was opened and no physical result is asserted by this audit.

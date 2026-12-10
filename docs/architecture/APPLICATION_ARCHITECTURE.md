# Application architecture

SCARAB is a single-process, local-first Qt desktop application. The entry point in
`src/scarab/app.py` composes the database manager, settings repository, theme manager, and
main window. The UI lives in `src/scarab/ui/`; catalog and research persistence operations
live in `src/scarab/services/`; classification definitions and SQLAlchemy records live in
`src/scarab/models/`; the database boundary is in `src/scarab/database/`.

The view layer sends record operations through `CatalogService` and routes user preferences
through `SettingsRepository`. The source editor stores and edits text only. There is
deliberately no script-execution service, firmware uploader, network service, or hardware
connection service. Future hardware functionality would require a separately approved
safety design and explicit authorization gates.

## Runtime flow

1. Construct `QApplication`, register bundled fonts, and initialize the user-local database.
2. Apply persisted theme and typography settings.
3. Compose the main window with navigable workspaces and a factual status bar.
4. Persist preferences and window geometry as the user changes them.
5. Dispose the database engine on shutdown.

The script catalog and source-editor boundaries are described in the
[repository architecture](REPOSITORY_ARCHITECTURE.md) and
[editor architecture](EDITOR_ARCHITECTURE.md). Restricted research is a separate
documentation-only record type; see the [research boundary](../security/RESEARCH_RECORD_BOUNDARIES.md).
Chronicle is a local service/UI layer over immutable revision snapshots and separate mutable
references; it introduces no network or execution path. Its implementation decisions are in
[Chronicle architecture](CHRONICLE_ARCHITECTURE.md).

`platformdirs` selects the OS-specific data directory. Qt `QSettings` stores native window
geometry and state; relational preferences are stored in SQLite.

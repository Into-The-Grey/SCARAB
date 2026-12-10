# Application architecture

SCARAB is a single-process, local-first Qt desktop application. The entry point in
`src/scarab/app.py` composes the database manager, settings repository, theme manager, and
main window. The UI lives in `src/scarab/ui/`; classification definitions and SQLAlchemy
records live in `src/scarab/models/`; the database boundary is in `src/scarab/database/`.

The view layer reads foundational metadata and routes user preferences through the settings
repository. There is deliberately no script-execution service, firmware uploader, network
service, or hardware connection service in 0.1.0. Future hardware functionality must be
isolated behind explicit application services and authorization gates.

## Runtime flow

1. Construct `QApplication`, register bundled fonts, and initialize the user-local database.
2. Apply persisted theme and typography settings.
3. Compose the main window with navigable workspaces and a factual status bar.
4. Persist preferences and window geometry as the user changes them.
5. Dispose the database engine on shutdown.

`platformdirs` selects the OS-specific data directory. Qt `QSettings` stores native window
geometry and state; relational preferences are stored in SQLite.

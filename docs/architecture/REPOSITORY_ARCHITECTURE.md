# Repository architecture

The ordinary script repository is implemented as a Qt model/view workspace backed by
`CatalogService`. `ScriptLibraryPage` coordinates the navigator, table, inspector, and
editor workspace; `ScriptTableModel` exposes records to a `QSortFilterProxyModel`. Database
transactions and record policy live in `src/scarab/services/catalog.py`, not in table cells.

## Data separation and restrictions

- `ScriptRecord` contains ordinary Arduino source and catalog metadata.
- `ResearchRecord` contains only documentation fields; it has no source-code field.
- Level 5 and restricted categories are rejected by catalog operations and reinforced with
  SQLite triggers. Research cannot be converted into a script by the application API.
- Imported `.ino` content is UTF-8 checked, size-limited, unreviewed, and inert. SCARAB does
  not execute it.
- Permanent deletion is an explicit user-confirmed action. Normal deletion moves a record to
  Trash and retains its revisions until permanent deletion.

See [research record boundaries](../security/RESEARCH_RECORD_BOUNDARIES.md) for the trust
boundary details.

## Search and organization

The catalog service searches ordinary record name, description, tags, category, platform,
notes, and source. Research search uses its own documentation-only fields and index. SQLite
FTS5 is used where available; if unavailable, the service checks all normalized query terms
against searchable content. User input is bound as values, never interpolated into SQL.
Search input is debounced in the UI.

The table supports the catalog's sort fields; the navigator supplies All, Favorites,
Recently opened/modified, Drafts, Categories, Tags, Archived, and Trash views. Category and
tag filters combine with platform, classification, review state, favorites, date, and text
search. Column state, navigator/inspector visibility, and splitter positions use persisted
settings.

Bulk organization can change a category and replace tag assignments for selected ordinary
records. The dialog states replacement semantics. Each per-record update is transactional
and records category/tag audit events; if a later record fails, the UI reports the error and
refreshes to show any earlier successful updates.

## Change history

Each committed content or metadata change creates a sequential `ScriptRevisionRecord` with a
source snapshot, metadata snapshot, UTC timestamp, author/reason provenance, predecessor
reference, optional summary, and SHA-256 checksums. Unchanged saves do not create a revision.
`ScriptDraftRecord` is separate and records a base revision so stale drafts cannot silently
overwrite newer content. Revision restore creates a new revision from the selected snapshot;
existing history is retained. Current classification and review status are preserved on restore.

`ChronicleDialog` presents read-only snapshots, source/documentation and metadata comparisons,
a filterable record timeline, checkpoints, bookmarks, annotations, and integrity results.
Mutable titles and references are stored separately from protected snapshots. Research history
contains metadata only and has no path to a source editor or executable export. See
[Chronicle architecture](CHRONICLE_ARCHITECTURE.md) for integrity, audit, and comparison details.
Advanced branching and merge workflows remain deferred.

## Audit trail

Catalog actions write local audit events with record identifiers and action-specific
metadata. Events cover record changes, classification/review/category/tag changes,
duplication, deletion/restoration, revisions, draft recovery, and file import/export.
Source snapshots and private research notes are not copied wholesale into audit details.

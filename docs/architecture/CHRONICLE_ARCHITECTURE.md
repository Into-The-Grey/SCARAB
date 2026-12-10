# Chronicle architecture

CHRONICLE is the v0.3 history, comparison, and audit layer. It is local-only and adds no
network or source-execution capability.

## Snapshot and reference model

- Script snapshots remain in `script_revisions`; research snapshots live in
  `research_revisions`, whose schema contains documentation metadata only.
- New script snapshots include sequential numbering, predecessor links, author/reason
  provenance, content and metadata checksums, and an optional restoration source.
- New research revisions include metadata-only snapshots and provenance. Existing research
  records receive a documentation-only initial revision during migration.
- SQLite triggers reject updates to snapshot-bearing revision columns. Mutable titles,
  checkpoints, bookmarks, and annotations use separate tables and cannot rewrite snapshots.
- Legacy script revisions are marked with legacy provenance and keep an unknown metadata
  checksum rather than receiving a false verification result.
- Restoring a historical revision writes a new revision. The current risk classification and
  review status are preserved; restoring research never creates or exposes executable source.

`CatalogService` owns ordinary script writes and restore behavior. `ChronicleService` owns
historical references, timeline queries, and documentation-only research restoration.
`ComparisonService` compares stored text and metadata without mutating either snapshot.

## Integrity and audit

`IntegrityService` checks database integrity, references, sequential history, and available
hashes without modifying repository content. A verification run writes only its own start and
completion/cancellation audit events. Legacy checksums are reported as unavailable, not
passed.

Search verification checks catalog projections against both optional FTS row sets for missing,
orphaned, duplicate, and stale rows. It does not rebuild indexes or validate all posting lists.
Cancellation is cooperative between verification steps; a single SQLite statement is not
interrupted. Diagnostics can be copied or exported without record identifiers or source text.

`AuditService` provides bounded pagination and filters for query, category, record/revision,
severity, result, and dates. The Audit Logs workspace inspects local event details and exports
only the current page as sanitized JSON. Export rows contain event ID, timestamp, category,
action, severity, and result; they omit record IDs, revision IDs, and event details.

## UI

`ChronicleDialog` is opened from the selected script or research record and the
`Ctrl+Shift+H` / `Meta+Shift+H` shortcut. It provides revision navigation, text/metadata
comparison, read-only snapshots, timeline filters, checkpoints, bookmarks, annotations, and
integrity results. Comparison presentation preferences are stored through
`SettingsRepository`. The same Carbon semantic tokens are used for added, removed, modified,
unchanged, and historical content.

Settings defaults retention previews to keep all revisions. A per-preview count can list older,
unprotected revisions and estimate their UTF-8 snapshot payload. Checkpoints, bookmarks,
annotations, titles, and restoration references protect their targets. The preview does not
write preferences or repository data and has no delete control.

Research history remains a metadata-only surface. The Research Vault and Chronicle dialog do
not use the ordinary source editor; neither can export research as executable source.

## Boundaries

- Integrity checks never auto-repair content.
- History restoration never overwrites an existing revision.
- Audit JSON export is intentionally narrower than the on-screen local inspector.
- Branching, merges, and distributed synchronization are not part of this milestone.

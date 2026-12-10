# Decision register

| ID | Decision | Rationale |
| --- | --- | --- |
| ADR-001 | Use Python 3.12+, PySide6, SQLite, SQLAlchemy 2, and Alembic. | Meets the requested native desktop stack and keeps normal operation local. |
| ADR-002 | Put the database under `platformdirs.user_data_path`. | Avoids repository pollution and follows OS conventions. |
| ADR-003 | Run Alembic upgrades before idempotent metadata seeding. | Makes schema versioning explicit and repeatable on startup. |
| ADR-004 | Centralize Carbon semantic tokens and apply via the theme manager. | Prevents per-view color drift and supports immediate theme switching. |
| ADR-005 | Bundle only the needed IBM Plex variants and Carbon SVGs. | Offers offline, cross-platform rendering with attribution and licenses. |
| ADR-006 | In 0.1.0, represent restricted research as category and risk metadata; superseded by ADR-012 in 0.2.0. | Preserves the baseline history while the current schema enforces stronger separation. |
| ADR-007 | Store window geometry with Qt `QSettings`, other preferences in SQLite. | Qt handles platform-native geometry restoration; the DB keeps app preferences queryable. |
| ADR-008 | Use explicit empty states instead of sample scripts or simulated hardware. | Prevents demo data and fabricated connection state from being mistaken for real records. |
| ADR-009 | Do not select a SCARAB project license. | No owner approval was supplied; third-party licenses are preserved independently. |
| ADR-010 | Keep Qt design tokens in typed Python mappings and generate no other platform outputs yet. | Qt is the only supported UI target; this avoids a duplicate, unused token source while keeping spacing, type, and colors centralized. |
| ADR-011 | Use a shared Carbon productive spacing scale and type scale, and give search an explicit no-results/clear state. | Reuse and accessibility require consistent sizing, visible labels, keyboard focus, and a recoverable empty search result. |
| ADR-012 | Keep ordinary scripts and restricted research in separate persistence models and tables. | Research documentation has no source field and cannot be opened, restored, or exported as executable source. |
| ADR-013 | Keep SQLite FTS5 optional and provide a safe all-terms substring fallback. | Search remains local and usable on SQLite builds without FTS5 while query input stays parameterized. |
| ADR-014 | Persist autosave drafts separately from immutable committed revisions. | Recovery must not create spurious revisions or silently replace a newer saved revision. |
| ADR-015 | Build the source editor on Qt `QPlainTextEdit` and `QSyntaxHighlighter`. | Native Qt controls retain platform integration and avoid introducing a heavyweight editor dependency. |
| ADR-016 | In v0.2, copy built-in template behavior and requirements into new script descriptions. Superseded for new v0.3 template records by ADR-020. | Catalog records remained aligned with the v0.2 schema while retaining template guidance. |
| ADR-017 | Keep immutable script/research snapshots separate from mutable Chronicle labels and references; verify hashes without rewriting legacy history. | Titles, checkpoints, bookmarks, and annotations must not mutate historical content. Legacy rows have no verifiable checksum and remain explicitly unverified rather than receiving a misleading retroactive claim. |
| ADR-018 | Restore historical content only by creating a new revision, preserving the current risk classification and review status. | A restore must preserve provenance and must not silently lower a record's current restrictions. Research restoration remains documentation-only. |
| ADR-019 | Make integrity verification read-only for repository content and export only sanitized audit metadata. | Verification must not repair or rewrite records. Diagnostic exports omit record/revision identifiers and event details that may contain private content. |
| ADR-020 | Persist boards, required libraries and expected behavior when creating records from known template definitions, retaining the description. | Historical descriptions are not a reliable metadata source; existing records remain valid without the new fields. |
| ADR-021 | Default to keeping all history and make the persisted keep-latest preference preview-only. Estimate UTF-8 snapshot payload and protect user-managed references and restoration sources. | Review should never rewrite or delete historical snapshots or imply that estimated bytes can be reclaimed. Explicit whole-record deletion remains separate. |
| ADR-022 | Verify indexed row projections without rebuilding indexes, and cancel cooperatively between safe verification checkpoints. | Catalog indexing and verification share a content contract without hidden repair. Optional FTS and partial cancellation remain visible in reports. |

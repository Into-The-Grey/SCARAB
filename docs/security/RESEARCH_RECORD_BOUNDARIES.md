# Research record boundaries

Restricted research is stored in `research_records`, separately from ordinary `scripts`.
Its fields cover title, description, observed behavior, classification, public references,
ATT&CK identifiers, defensive observations, detection considerations, mitigations, review
status, and restrictions. There is no executable source column.

The Research Vault uses a documentation editor that exposes only those fields and supports
Markdown/JSON metadata export. Research search indexes documentation metadata only. The
source editor accepts ordinary script IDs and rejects Level 5 or restricted-category
records; restore/export service operations enforce the same policy. SQLite triggers reject
restricted rows even when writes bypass the application service.

Imported scripts are treated as untrusted text, begin unreviewed and unclassified, are
UTF-8/size checked, and are not executed. Risk labels do not establish authorization or
safety. SCARAB does not compile, execute, upload, or deploy scripts.

These are application boundaries, not a guarantee against a user who directly modifies
their local database or application installation.

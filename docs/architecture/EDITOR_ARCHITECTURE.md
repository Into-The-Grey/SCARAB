# Editor architecture

The ordinary script editor is a native Qt workspace. `SourceEditor` subclasses
`QPlainTextEdit`; `CppSyntaxHighlighter` subclasses `QSyntaxHighlighter`; and
`EditorWorkspace` owns tabs, record association, save state, drafts, and session persistence.
The implementation does not add WebEngine, QScintilla, Monaco, or another editor framework.

## Editing and theme behavior

The editor provides line numbers, current-line and bracket matching, C/C++/Arduino syntax
highlighting, find/replace, indentation preferences, tabs/spaces, optional wrapping and
whitespace, go-to-line, and cursor position. Syntax colors resolve through semantic Carbon
tokens, so the four themes use the shared theme manager rather than per-theme widget styles.

Editor preferences and session state use `SettingsRepository`. Session entries retain record
IDs, cursor positions, scroll offsets, and active tab. The editor applies configured font
size, indentation, auto-indent, line-number, current-line, wrapping, and whitespace behavior
to all open tabs.

## Draft lifecycle

Autosave is enabled by default at 30 seconds. Modified text is written to
`script_drafts`; it does not create a committed revision. On reopen, the recovery dialog
shows the saved source and draft, offers compare/recover/discard/later choices, and detects
when the saved base revision changed. Conflicting drafts may be kept as a working copy but
cannot silently replace current saved source.

Explicit saves compare current content and metadata before creating revisions. Closing a
modified tab prompts to save, keep a draft, or cancel. Application shutdown uses the same
guard for open tabs.

## Revision history

The history dialog is read-only except for an explicit restore action. It previews a selected
historical source snapshot and compares two selected revisions. Restoring is disabled while
the current editor has unsaved changes; when allowed, it creates a new revision and updates
the open tab. Historical revisions are never overwritten.

## Safety boundary

The editor opens ordinary script records only. Level 5 and restricted-category records are
rejected by the service-backed open path. It provides no compile, run, hardware, upload, or
deployment action. Research documentation uses a separate editor without an executable
source field.

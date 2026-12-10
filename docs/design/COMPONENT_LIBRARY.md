# Component library

Reusable native widgets in `src/scarab/ui/components.py` currently include:

- Empty state with accessible heading and explanatory text.
- Risk tag with a semantic color and a tooltip containing textual review restrictions.
- Icon button with an accessible name and tooltip.
- Section heading and inline status presentation.

The application shell and script library use native Qt navigation buttons, line edits, combo
boxes, checkboxes, tables, splitters, and menus. The ordinary source editor is a
`QPlainTextEdit`-based component with line-number gutter and semantic syntax highlighting;
revision history is read-only except for an explicit restore action. Research documentation
uses a separate editor without an executable-source field. See the [component manifest](component-manifest.json)
and [editor design](EDITOR_DESIGN.md) for contracts and boundaries.

The Chronicle workspace adds a read-only snapshot/comparison panel, revision navigator,
timeline, annotation editor, integrity findings, and filterable audit explorer. Chronicle
controls use persisted preferences and existing semantic Carbon theme tokens. Research
snapshots remain documentation-only.

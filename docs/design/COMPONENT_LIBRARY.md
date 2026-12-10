# Component library

Reusable native widgets in `src/scarab/ui/components.py` currently include:

- Empty state with accessible heading and explanatory text.
- Risk tag with a semantic color and a tooltip containing textual review restrictions.
- Icon button with an accessible name and tooltip.
- Section heading and inline status presentation.

The application shell and script library use native Qt navigation buttons, line edits, combo
boxes, checkboxes, tables, splitters, and menus. The library remains deliberately incremental;
modal, toast, pagination, content-switcher, and editing controls are not exposed as unused
components in this foundation milestone.

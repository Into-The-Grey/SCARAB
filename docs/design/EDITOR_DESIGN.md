# Editor design

The editor follows the existing Carbon-inspired native Qt design system; it is not a new
visual identity. It uses IBM Plex Mono through the shared code-font helper, existing spacing
tokens, semantic palette roles, and the same White, Gray 10, Gray 90, and Gray 100 themes.

## UI structure

- The library table and editor occupy the center panel; the inspector remains available at
  the right.
- Open documents appear as square-cornered Qt tabs with an unsaved marker. Save, Save all,
  Close all, and Revision history are explicit actions.
- The editor has a visible line-number gutter, optional current-line treatment, cursor
  position status, and named editing controls.
- Revision snapshots and comparison output are read-only.
- Draft recovery labels the saved revision and autosaved draft separately, with explicit
  recovery, comparison, discard, or later choices.

The source editor uses semantic token roles listed in
[syntax highlighting](SYNTAX_HIGHLIGHTING.md). It does not color-code risk as a substitute
for readable text or provide attack-specific completions.

## Accessibility and verification

Controls have accessible names and use native Qt keyboard behavior. Contrast is inherited
from theme semantic tokens rather than hardcoded per widget. Native screen-reader output,
keyboard/focus order, high-DPI rendering, and manual review in each theme remain release
checks; the implementation report records exactly what was and was not tested.

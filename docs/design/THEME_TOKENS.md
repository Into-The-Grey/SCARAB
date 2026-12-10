# Theme tokens

The application centralizes semantic roles and validates required token coverage before
applying a theme. Palette roles follow the Carbon v10 theme files (`white.ts`, `g10.ts`,
`g90.ts`, `g100.ts`) in the upstream revision recorded in `THIRD_PARTY_NOTICES.md`.

Required roles include background and interaction states; layers 01–03; fields and borders;
primary, secondary, placeholder, disabled, inverse, and warning-surface text; primary, secondary, and disabled
icons; links and focus; interactive and button variants; success, warning, error,
information, and overlay colors.

Colors are mapped by semantic purpose rather than assigned ad hoc by individual views.
Carbon's core references are preserved: White background `#ffffff`; Gray 10 background
`#f4f4f4`; Gray 90 background `#262626`; Gray 100 background `#161616`; primary interactive
blue `#0f62fe`; and the Carbon gray text roles. The Gray 100 palette is the default.

`System` resolves to White or Gray 100 based on Qt's current color-scheme hint. Theme switching
updates the Qt palette, application stylesheet, and bundled SVG icon colors without restart.
Placeholder and warning-surface text tokens are assigned explicit foregrounds; critical text
pairs are covered by automated WCAG contrast-threshold tests in `tests/unit/test_themes.py`.

## Layout and typography

The canonical Carbon productive spacing scale is in `src/scarab/ui/themes/spacing.py`; Qt
layouts and shared QSS use its `spacing()` helper. Shared type sizes and IBM Plex font helpers
are in `src/scarab/ui/themes/typography.py`. Avoid local spacing, font-size, and color values
in views. The application stylesheet supplies an explicit focus-token border for buttons and
text-entry controls.

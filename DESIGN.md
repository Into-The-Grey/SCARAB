# SCARAB design guidance

SCARAB is a native Qt desktop application. Follow the established Carbon-inspired system;
do not add per-view color, spacing, typography, or component styles.

## Sources of truth

- Semantic color roles and four theme palettes: `src/scarab/ui/themes/tokens.py`
- Productive spacing scale: `src/scarab/ui/themes/spacing.py`
- Type sizes and bundled font helpers: `src/scarab/ui/themes/typography.py`
- Application-wide Qt styling and focus states: `src/scarab/ui/themes/theme_manager.py`
- Reusable widgets and documented component contracts: `src/scarab/ui/components.py` and
  `docs/design/component-manifest.json`
- Editor and repository behavior: `docs/architecture/EDITOR_ARCHITECTURE.md` and
  `docs/architecture/REPOSITORY_ARCHITECTURE.md`

Use semantic color roles and `spacing()` values instead of raw colors or spacing literals.
Use `TYPE_SIZES` or the font helpers instead of adding local type scales. Themes must map
existing semantic roles rather than introduce theme-specific widget overrides.

## UI principles

- Keep the square-cornered, information-dense Carbon visual language.
- Keep all application data and behavior local-first.
- Use visible labels for form controls; placeholders supplement labels and never replace them.
- Give icon-only controls an accessible name and tooltip.
- Preserve visible keyboard focus and provide text alongside status or risk color.
- Design explicit first-use, no-results, disabled, and error states. Do not invent records,
  device connections, or operational activity to fill empty screens.
- Keep restricted research non-executable and non-deployable.

## Components and states

See `docs/design/component-manifest.json` for the widget contracts and accessibility notes.
The script-library search has a visible label, a result count, a no-results message, and a
clear-search action. The no-results message is plain text so search terms are not interpreted
as rich text.

The source editor uses IBM Plex Mono, semantic syntax tokens, and the same four theme
palettes. Revision previews are read-only; research documentation uses a separate editor
without an executable-source field.

## Platform and verification

Qt native widgets provide the platform accessibility bridge and keyboard behavior. Verify
the app with a screen reader and keyboard on each supported operating system before release.
The desktop window has a 1000-by-650 logical-pixel minimum size; web-only viewport and
browser automation checks do not represent its responsive behavior.

# Design system

SCARAB adapts IBM Carbon's enterprise product principles to native Qt widgets. It is not an
official IBM implementation. UI styling is centralized in
`src/scarab/ui/themes/theme_manager.py`; semantic palette values live in
`src/scarab/ui/themes/tokens.py`. The productive spacing scale lives in
`src/scarab/ui/themes/spacing.py`; type sizes and font helpers live in
`src/scarab/ui/themes/typography.py`.

## Themes and tokens

The four official Carbon themes are available: White, Gray 10, Gray 90, and Gray 100. Gray 100
is the first-run default; System resolves to the current Qt operating-system color scheme.
Token role mappings and validation are documented in [THEME_TOKENS.md](THEME_TOKENS.md).

## Typography and icons

The application bundles IBM Plex Sans Regular/Medium, IBM Plex Mono Regular, and IBM Plex Sans
Condensed SemiBold. Carbon SVG loading and theme coloring are centralized in the icon manager.
See [TYPOGRAPHY.md](TYPOGRAPHY.md) and [THIRD_PARTY_NOTICES.md](../../THIRD_PARTY_NOTICES.md).

## Native Qt adaptations

Carbon principles are adapted using `QMainWindow`, `QSplitter`, `QStackedWidget`, Qt tables,
menus, and standard focus/navigation semantics. Components are square-cornered and information
dense. Unsupported views use explicit empty states rather than fabricated data or connections.

Visible form labels supplement accessible names. Keyboard focus uses the semantic focus token.
Library search has a result count and an explicit, clearable no-results state. The reusable
component contracts are listed in [component-manifest.json](component-manifest.json); agent
guidance is available in the repository [DESIGN.md](../../DESIGN.md).

The script editor uses IBM Plex Mono, the shared spacing scale, and semantic syntax colors in
all four themes. It is built from Qt-native text controls; research documentation is edited
in a separate, source-free workspace.

Python mappings remain the source of truth for tokens because the product is native Qt and has
no web, iOS, Android, or generated-token consumer. Adding another platform should introduce
generated outputs rather than a second manually maintained token set.

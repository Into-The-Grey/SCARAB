# Contributing

## Development setup

Use Python 3.12+ and `uv sync --extra dev`. Work in the `src/scarab` package and follow the
separation between presentation, persistence, and application configuration. Keep resources
and runtime data outside source unless they are approved, licensed application assets.

## Checks

Run `./scripts/check.sh`. Tests use temporary SQLite databases and Qt's offscreen
platform. Do not use a developer's real database in tests.

## Safety and scope

Changes must preserve SCARAB's local-first behavior. This milestone is limited to interface,
catalog, editor, settings, and defensive documentation. Imported source remains untrusted
and inert. Do not add script execution, operational payloads, automated attack generation,
hardware control, or firmware deployment under the current scope.

## Licensing

No license has been selected for SCARAB itself. Keep upstream license notices with bundled
fonts and icons; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

# Contributing

## Development setup

Use Python 3.12+ and `uv sync --extra dev`. Work in the `src/scarab` package and follow the
separation between presentation, persistence, and application configuration. Keep resources
and runtime data outside source unless they are approved, licensed application assets.

## Checks

Run `uv run scripts/check.sh`. Tests use temporary SQLite databases and Qt's offscreen
platform. Do not use a developer's real database in tests.

## Safety and scope

Changes must preserve SCARAB's local-first behavior. This milestone is limited to interface,
catalog metadata foundations, settings, and defensive documentation. Do not add operational
payloads, automated attack generation, or firmware deployment under the 0.1.0 scope.

## Licensing

No license has been selected for SCARAB itself. Keep upstream license notices with bundled
fonts and icons; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

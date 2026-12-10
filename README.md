# SCARAB

SCARAB (Script Catalog and Arduino Repository for Automation Builds) is a local-first
desktop foundation for organizing Arduino automation records, diagnostics, authorized
security testing, and defensive research documentation.

**Version:** 0.3.0

**Status:** Local repository, native source editor, and CHRONICLE history workspace.
Compilation, firmware deployment, hardware control, and operational payloads are
intentionally not implemented.

SCARAB is an independent project and is not an IBM product or affiliated with IBM.

## Requirements

- Python 3.12 or newer
- `uv` (recommended) or another PEP 517-compatible installer
- macOS, Windows, or Linux desktop environment

## Install and run

```sh
uv sync --extra dev
uv run scarab
```

Equivalent module launch:

```sh
uv run python -m scarab
```

The database is created under the current user's platform-specific application data
directory, never in the repository. See [development setup](docs/development/DEVELOPMENT_SETUP.md).

## Validate

```sh
./scripts/check.sh
```

`scripts/check.sh` runs Ruff lint and format checks, then the automated tests with Qt's
offscreen platform. See the [testing guide](docs/development/TESTING_GUIDE.md).

## Architecture and design

- [Application architecture](docs/architecture/APPLICATION_ARCHITECTURE.md)
- [Database architecture](docs/architecture/DATABASE_ARCHITECTURE.md)
- [Repository architecture](docs/architecture/REPOSITORY_ARCHITECTURE.md)
- [Editor architecture](docs/architecture/EDITOR_ARCHITECTURE.md)
- [Design system](docs/design/DESIGN_SYSTEM.md)
- [Editor design](docs/design/EDITOR_DESIGN.md)
- [Agent design guidance](DESIGN.md) and [component contracts](docs/design/component-manifest.json)
- [Risk classification](docs/security/RISK_CLASSIFICATION.md)
- [Research record boundaries](docs/security/RESEARCH_RECORD_BOUNDARIES.md)
- [Decision register](docs/decisions/DECISION_REGISTER.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)

## Safety boundaries

Imported source is unreviewed, inert catalog data and is never executed by SCARAB.
Restricted research is stored separately as documentation and cannot be opened in the
source editor or exported as an `.ino` file. This milestone does not provide compilation,
payload generation, firmware flashing, hardware control, or deployment. Do not use SCARAB
to test systems without explicit authorization.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). No project software license has been selected;
third-party resource licenses are documented separately.

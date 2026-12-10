# Development setup

## Prerequisites

- Python 3.12+
- `uv` recommended
- A desktop session for interactive GUI use

## Install and launch

From the repository root:

```sh
uv sync --extra dev
uv run scarab
```

or `uv run python -m scarab`. The first run creates a database below the current user's
platformdirs application data location and applies Alembic migrations.

## Repository layout

- `src/scarab`: application package and bundled licensed resources.
- `migrations`: Alembic environment and versioned schema.
- `tests`: unit, integration, and UI tests.
- `docs`: architecture, design, development, decisions, and safety documentation.
- `scripts`: repeatable quality checks.

Use `.venv` for the project environment. Never put runtime databases or restricted research
records in the repository.

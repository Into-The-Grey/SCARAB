# Testing guide

Run the complete local quality gate with:

```sh
uv run scripts/check.sh
```

The script runs Ruff lint, Ruff format verification, and pytest using
`QT_QPA_PLATFORM=offscreen`. Tests initialize their own temporary file-backed SQLite
databases, exercise migrations and idempotent category/risk seeding, and use pytest-qt for
navigation and UI initialization.

No test connects to hardware or modifies a user's application database. The CI workflow
runs the same checks on macOS, Windows, and Linux; only the current host's result should be
claimed as locally verified.

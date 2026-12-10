#!/usr/bin/env sh
set -eu

if command -v uv >/dev/null 2>&1; then
    uv run ruff check .
    uv run ruff format --check .
    QT_QPA_PLATFORM=offscreen uv run pytest
else
    ruff check .
    ruff format --check .
    QT_QPA_PLATFORM=offscreen pytest
fi

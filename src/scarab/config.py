"""Application configuration and operating-system data paths."""

from pathlib import Path

from platformdirs import user_data_path

APP_NAME = "SCARAB"
APP_AUTHOR = "SCARAB Project"


def application_data_dir() -> Path:
    """Return the platform-specific, per-user SCARAB data directory."""
    path = user_data_path(APP_NAME, APP_AUTHOR, ensure_exists=True)
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_database_path() -> Path:
    return application_data_dir() / "scarab.sqlite3"

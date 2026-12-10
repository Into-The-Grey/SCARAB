"""Small repositories for persisted application preferences."""

import json

from scarab.database.manager import DatabaseManager


class SettingsRepository:
    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    def get(self, key: str, default: object = None) -> object:
        raw = self._database.read_setting(key)
        if raw is None:
            return default
        return json.loads(raw)

    def set(self, key: str, value: object) -> None:
        self._database.write_setting(key, json.dumps(value, ensure_ascii=False))

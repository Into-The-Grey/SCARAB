from sqlalchemy import func, select

from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.models.entities import AppSetting, CategoryRecord, RiskRecord


def test_migrations_seed_and_restart_idempotently(database):
    assert database.health_check()
    assert database.schema_version() == "0002_repository"

    database.initialize()
    with database.session_scope() as session:
        assert session.scalar(select(func.count()).select_from(CategoryRecord)) == 13
        assert session.scalar(select(func.count()).select_from(RiskRecord)) == 6


def test_settings_persist_between_database_instances(tmp_path):
    path = tmp_path / "preferences.sqlite3"
    first = DatabaseManager(path)
    first.initialize()
    SettingsRepository(first).set("appearance.theme", "white")
    first.close()

    second = DatabaseManager(path)
    second.initialize()
    assert SettingsRepository(second).get("appearance.theme") == "white"
    with second.session_scope() as session:
        assert session.get(AppSetting, "appearance.theme") is not None
    second.close()


def test_database_transaction_rolls_back_on_error(database):
    try:
        with database.session_scope() as session:
            session.add(CategoryRecord(identifier="transient", name="Transient", description=""))
            raise RuntimeError("rollback")
    except RuntimeError:
        pass

    with database.session_scope() as session:
        assert session.get(CategoryRecord, "transient") is None

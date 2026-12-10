from alembic import command
from sqlalchemy import text

from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.models.entities import AppSetting, CategoryRecord


def test_v01_database_upgrade_preserves_existing_data(tmp_path):
    database = DatabaseManager(tmp_path / "v01.sqlite3")
    command.upgrade(database._alembic_config(), "0001_foundation")
    database.write_setting("appearance.theme", '"white"')
    with database.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO categories (identifier, name, description, restricted) "
                "VALUES (:identifier, :name, :description, :restricted)"
            ),
            {
                "identifier": "custom",
                "name": "Existing custom category",
                "description": "Created before the repository migration.",
                "restricted": False,
            },
        )

    database.initialize()

    assert database.schema_version() == "0002_repository"
    assert SettingsRepository(database).get("appearance.theme") == "white"
    with database.session_scope() as session:
        category = session.get(CategoryRecord, "custom")
        setting = session.get(AppSetting, "appearance.theme")
        assert category is not None
        assert category.system_defined is True
        assert setting is not None
        table_names = set(
            session.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'")).scalars()
        )
        assert {"scripts", "tags", "research_records", "script_revisions"} <= table_names
    database.close()

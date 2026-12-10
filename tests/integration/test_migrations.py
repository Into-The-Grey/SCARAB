from alembic import command
from sqlalchemy import text

from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.models.classifications import CategoryId, RiskLevel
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

    assert database.schema_version() == "0003_chronicle"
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
        assert {
            "scripts",
            "tags",
            "research_records",
            "script_revisions",
            "research_revisions",
            "history_checkpoints",
            "revision_bookmarks",
            "revision_annotations",
        } <= table_names
    database.close()


def test_v02_revision_history_is_preserved_by_chronicle_upgrade(tmp_path):
    database = DatabaseManager(tmp_path / "v02.sqlite3")
    database.initialize()
    command.downgrade(database._alembic_config(), "0002_repository")
    with database.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO scripts "
                "(id, name, description, category_id, platform, language, source_text, "
                "risk_level, review_status, is_favorite, created_at, modified_at, "
                "current_revision, is_draft, is_archived, notes) "
                "VALUES ('script-1', 'Existing', '', :category_id, 'Any', 'Arduino C++', "
                "'void setup() {}', :risk_level, 'reviewed', 0, CURRENT_TIMESTAMP, "
                "CURRENT_TIMESTAMP, "
                "1, 0, 0, '')"
            ),
            {
                "category_id": CategoryId.TEMPLATES.value,
                "risk_level": int(RiskLevel.BENIGN),
            },
        )
        connection.execute(
            text(
                "INSERT INTO script_revisions "
                "(id, script_id, revision_number, source_snapshot, metadata_snapshot, "
                "created_at, change_summary, content_checksum) "
                "VALUES ('revision-1', 'script-1', 1, 'void setup() {}', '{}', "
                "CURRENT_TIMESTAMP, 'Initial save', :checksum)"
            ),
            {"checksum": "a" * 64},
        )

    database.initialize()

    with database.engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT id, source_snapshot, content_checksum, previous_revision_id, "
                "creation_reason, metadata_checksum FROM script_revisions "
                "WHERE id = 'revision-1'"
            )
        ).one()
    assert tuple(row[:3]) == ("revision-1", "void setup() {}", "a" * 64)
    assert row.previous_revision_id is None
    assert row.creation_reason == "legacy"
    assert row.metadata_checksum is None
    database.close()

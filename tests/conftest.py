import pytest

from scarab.database.manager import DatabaseManager


@pytest.fixture
def database(tmp_path):
    manager = DatabaseManager(tmp_path / "test.sqlite3")
    manager.initialize()
    yield manager
    manager.close()

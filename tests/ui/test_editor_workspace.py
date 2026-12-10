from scarab.database.repositories import SettingsRepository
from scarab.models.classifications import CategoryId
from scarab.services.catalog import CatalogService
from scarab.ui.editor_workspace import EditorWorkspace
from scarab.ui.themes.tokens import ThemeName


def test_editor_tabs_autosave_and_save_are_catalog_backed(qtbot, database):
    settings = SettingsRepository(database)
    settings.set("editor.restore_session", False)
    catalog = CatalogService(database)
    script = catalog.create_script(
        name="Workspace test",
        description="A benign editor test record.",
        category_id=CategoryId.TEMPLATES.value,
        source_text="void setup() {}\n",
    )
    workspace = EditorWorkspace(catalog, settings, lambda: ThemeName.GRAY100)
    qtbot.addWidget(workspace)

    editor = workspace.open_script(script.id)
    assert workspace.open_script(script.id) is editor
    assert workspace.tabs.count() == 1
    editor.selectAll()
    editor.insertPlainText("void setup() { Serial.begin(9600); }\n")
    workspace.autosave_modified()
    assert catalog.get_draft(script.id) is not None

    assert workspace.save_current()
    saved = catalog.get_script(script.id)
    assert saved is not None
    assert saved.source_text == "void setup() { Serial.begin(9600); }\n"
    assert saved.current_revision == 2
    assert catalog.get_draft(script.id) is None

    assert workspace.prepare_close()
    assert workspace.tabs.count() == 0
    assert settings.get("editor.session") == []


def test_multiple_tabs_restore_positions_and_close_other_tabs(qtbot, database):
    settings = SettingsRepository(database)
    settings.set("editor.restore_session", False)
    catalog = CatalogService(database)
    scripts = [
        catalog.create_script(
            name=f"Session record {index}",
            category_id=CategoryId.TEMPLATES.value,
            source_text="first line\nsecond line\nthird line\n",
        )
        for index in range(3)
    ]
    workspace = EditorWorkspace(catalog, settings, lambda: ThemeName.GRAY100)
    qtbot.addWidget(workspace)
    editors = {script.id: workspace.open_script(script.id) for script in scripts}
    assert workspace.open_script(scripts[0].id) is editors[scripts[0].id]
    editors[scripts[1].id].go_to_line(2)
    cursor = editors[scripts[1].id].textCursor()
    cursor.movePosition(cursor.MoveOperation.Right, cursor.MoveMode.MoveAnchor, 3)
    editors[scripts[1].id].setTextCursor(cursor)
    workspace._persist_session()

    restored = EditorWorkspace(catalog, settings, lambda: ThemeName.GRAY100)
    qtbot.addWidget(restored)
    restored.restore_session()
    assert restored.tabs.count() == 3
    assert restored._editors[scripts[1].id].cursor_position() == (2, 4)

    keep = restored._editors[scripts[1].id]
    restored.tabs.setCurrentWidget(keep)
    assert restored.close_other_tabs()
    assert restored.tabs.count() == 1
    assert restored.current_editor is keep

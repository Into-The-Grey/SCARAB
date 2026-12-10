from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox
from sqlalchemy import select

from scarab.database.repositories import SettingsRepository
from scarab.models.classifications import CategoryId, RiskLevel
from scarab.models.entities import AuditEvent
from scarab.services.catalog import CatalogService
from scarab.services.fileio import ScriptFileService
from scarab.ui.editor import SourceEditor
from scarab.ui.editor_workspace import EditorWorkspace, RevisionHistoryDialog
from scarab.ui.library import BulkOrganizationDialog, LabelManagementDialog, ScriptLibraryPage
from scarab.ui.research import ResearchVaultPage
from scarab.ui.themes.tokens import ThemeName


def test_library_filters_selects_and_saves_inspector_metadata(qtbot, database):
    settings = SettingsRepository(database)
    settings.set("editor.restore_session", False)
    catalog = CatalogService(database)
    tag = catalog.create_tag("bench")
    target = catalog.create_script(
        name="Serial diagnostic",
        description="A local serial-port diagnostic.",
        category_id=CategoryId.TEMPLATES.value,
        source_text="void setup() {}\n",
        tags=[tag.id],
    )
    target = catalog.update_script(
        target.id,
        name=target.name,
        description=target.description,
        category_id=target.category_id,
        platform=target.platform,
        language=target.language,
        source_text=target.source_text,
        risk_level=target.risk_level,
        review_status=target.review_status,
        notes=target.notes,
        author=target.author,
        is_favorite=True,
    )
    catalog.create_script(
        name="Display diagnostic",
        category_id=CategoryId.TEMPLATES.value,
        source_text="void loop() {}\n",
    )
    page = ScriptLibraryPage(settings, catalog, database, lambda: ThemeName.GRAY100)
    qtbot.addWidget(page)

    page.search.setText("serial-port")
    page._apply_filters()
    assert [record.id for record in page.table_model.records] == [target.id]
    page.table.selectRow(0)
    assert page.inspector.name.text() == "Serial diagnostic"
    assert page.inspector.favorite.isChecked()
    assert page.inspector._tag_boxes[tag.id].isChecked()

    page.inspector.name.setText("Updated diagnostic")
    page.inspector._save()
    updated = catalog.get_script(target.id)
    assert updated is not None
    assert updated.name == "Updated diagnostic"

    page.clear_filters()
    assert len(page.table_model.records) == 2
    page.favorite_filter.setChecked(True)
    page._apply_filters()
    assert [record.id for record in page.table_model.records] == [target.id]


def test_library_bulk_organization_updates_categories_tags_and_audit(qtbot, database, monkeypatch):
    settings = SettingsRepository(database)
    settings.set("editor.restore_session", False)
    catalog = CatalogService(database)
    tag = catalog.create_tag("approved-lab")
    scripts = [
        catalog.create_script(
            name=f"Ordinary sketch {index}",
            category_id=CategoryId.TEMPLATES.value,
            source_text="void setup() {}\n",
        )
        for index in range(2)
    ]
    page = ScriptLibraryPage(settings, catalog, database, lambda: ThemeName.GRAY100)
    qtbot.addWidget(page)
    for row in range(2):
        page.table.selectionModel().select(
            page.table.model().index(row, 0),
            QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
        )
    assert len(page._selected_records()) == 2

    def apply_organization(dialog):
        dialog.category.setCurrentIndex(dialog.category.findData(CategoryId.DIAGNOSTICS.value))
        dialog.replace_tags.setChecked(True)
        dialog.tag_boxes[tag.id].setChecked(True)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(BulkOrganizationDialog, "exec", apply_organization)
    page._organize_selected()

    for script in scripts:
        updated = catalog.get_script(script.id)
        assert updated is not None
        assert updated.category_id == CategoryId.DIAGNOSTICS.value
        assert [assigned.id for assigned in updated.tags] == [tag.id]
    with database.session_scope() as session:
        event_types = set(session.scalars(select(AuditEvent.event_type)))
    assert "category-changed" in event_types
    assert "record-tags-changed" in event_types


def test_renaming_custom_category_preserves_its_description(qtbot, database, monkeypatch):
    catalog = CatalogService(database)
    original = catalog.create_category("Bench Notes", "A description to preserve.")
    dialog = LabelManagementDialog(catalog)
    qtbot.addWidget(dialog)
    item = next(
        dialog.categories.item(row)
        for row in range(dialog.categories.count())
        if dialog.categories.item(row).data(Qt.ItemDataRole.UserRole) == original.identifier
    )
    dialog.categories.setCurrentItem(item)
    monkeypatch.setattr(
        QInputDialog,
        "getText",
        staticmethod(lambda *_args, **_kwargs: ("Lab Notes", True)),
    )

    dialog._rename_category()

    renamed = next(
        entry for entry in catalog.list_categories() if entry.identifier == original.identifier
    )
    assert renamed.name == "Lab Notes"
    assert renamed.description == "A description to preserve."


def test_revision_history_previews_compares_and_restores_as_new_revision(
    qtbot, database, monkeypatch
):
    settings = SettingsRepository(database)
    settings.set("editor.restore_session", False)
    catalog = CatalogService(database)
    script = catalog.create_script(
        name="Revision history",
        category_id=CategoryId.TEMPLATES.value,
        source_text="void setup() {}\n",
    )
    catalog.update_script(
        script.id,
        name=script.name,
        description=script.description,
        category_id=script.category_id,
        platform=script.platform,
        language=script.language,
        source_text="void setup() { Serial.begin(9600); }\n",
        risk_level=script.risk_level,
        review_status=script.review_status,
        notes=script.notes,
        author=script.author,
    )
    workspace = EditorWorkspace(catalog, settings, lambda: ThemeName.GRAY100)
    qtbot.addWidget(workspace)
    editor = workspace.open_script(script.id)

    dialog = RevisionHistoryDialog(catalog, catalog.get_script(script.id), allow_restore=True)
    qtbot.addWidget(dialog)
    dialog.table.selectRow(0)
    assert dialog.preview.toPlainText() == "void setup() {}\n"
    for row in (0, 1):
        dialog.table.selectionModel().select(
            dialog.table.model().index(row, 0),
            QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
        )
    assert len(dialog._selected_revisions()) == 2
    dialog._compare_selected()
    assert "revision-1" in dialog.preview.toPlainText()
    assert "revision-2" in dialog.preview.toPlainText()

    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *_args, **_kwargs: QMessageBox.StandardButton.Yes),
    )

    def restore_first_revision(history_dialog):
        history_dialog.table.selectRow(0)
        history_dialog._restore_selected()
        return 1

    monkeypatch.setattr(RevisionHistoryDialog, "exec", restore_first_revision)
    workspace.show_revision_history()
    restored = catalog.get_script(script.id)
    assert restored is not None
    assert restored.current_revision == 3
    assert restored.source_text == "void setup() {}\n"
    assert editor.document().toPlainText() == "void setup() {}\n"


def test_research_vault_search_and_editor_remain_documentation_only(qtbot, database):
    catalog = CatalogService(database)
    files = ScriptFileService(catalog, database)
    record = catalog.create_research_record(
        title="Input handling note",
        risk_level=RiskLevel.PURE_MALICE,
        defensive_observations="Validate every external input.",
        mitigation_notes="Use strict allowlists.",
    )
    page = ResearchVaultPage(catalog, files)
    qtbot.addWidget(page)

    assert page.table.rowCount() == 1
    page.open_record(record.id)
    assert page.editor.title.text() == "Input handling note"
    assert page.editor._field_editors["defensive_observations"].toPlainText() == (
        "Validate every external input."
    )
    assert not hasattr(page.editor, "source_text")
    assert page.findChildren(SourceEditor) == []

    page.search.setText("strict allowlists")
    assert page.table.rowCount() == 1
    page.search.setText("does-not-exist")
    assert page.table.rowCount() == 0
    assert not page.empty_state.isHidden()

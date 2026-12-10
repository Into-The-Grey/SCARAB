import json
from datetime import UTC, datetime
from threading import Event

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog

from scarab.database.repositories import SettingsRepository
from scarab.models.chronicle import RevisionReason
from scarab.models.classifications import CategoryId, RiskLevel
from scarab.models.entities import AuditEvent
from scarab.services.catalog import CatalogService
from scarab.services.chronicle import ChronicleService, HistoryRecordType
from scarab.services.fileio import ScriptFileService
from scarab.services.integrity import (
    IntegrityFinding,
    IntegrityReport,
    IntegrityService,
    IntegrityStatus,
)
from scarab.ui.chronicle import ChronicleDialog, ComparisonPanel
from scarab.ui.library import ScriptLibraryPage
from scarab.ui.research import ResearchVaultPage
from scarab.ui.themes.theme_manager import ThemeManager
from scarab.ui.themes.tokens import ThemeName, theme_tokens
from scarab.ui.views import AuditPage


def test_comparison_rerender_preserves_exact_historical_text(qtbot, database):
    settings = SettingsRepository(database)
    panel = ComparisonPanel(settings, lambda: ThemeName.GRAY100)
    qtbot.addWidget(panel)

    before = "alpha \r\nlast line"
    after = "alpha\nlast line\n"
    initial = panel.compare(before, after, before_label="r1", after_label="r2")
    panel.context.setValue(5)

    assert panel._before_text == before
    assert panel._after_text == after
    assert panel._comparison is not None
    assert panel._comparison.stats == initial.stats
    assert panel._comparison.stats.line_ending_changed
    assert panel._comparison.stats.eof_newline_changed


def test_chronicle_dialog_shows_history_for_script_and_documentation(qtbot, database):
    settings = SettingsRepository(database)
    catalog = CatalogService(database)
    script = catalog.create_script(
        name="Chronicle UI",
        category_id=CategoryId.TEMPLATES.value,
        source_text="void setup() {}\n",
    )
    script = catalog.update_script(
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
    script_dialog = ChronicleDialog(
        database,
        catalog,
        HistoryRecordType.SCRIPT,
        script.id,
        settings,
        lambda: ThemeName.GRAY100,
    )
    qtbot.addWidget(script_dialog)
    assert script_dialog.revision_table.rowCount() == 2
    assert script_dialog.timeline_table.rowCount() >= 2
    assert script_dialog.comparison._comparison is not None
    assert script_dialog.comparison._comparison.stats.modified_lines == 1

    research = catalog.create_research_record(
        title="Documentation history",
        risk_level=RiskLevel.PURE_MALICE,
        description="First documentation version.",
    )
    catalog.update_research_record(
        research.id,
        title=research.title,
        description="Second documentation version.",
        risk_level=research.risk_level,
        review_status=research.review_status,
    )
    research_dialog = ChronicleDialog(
        database,
        catalog,
        HistoryRecordType.RESEARCH,
        research.id,
        settings,
        lambda: ThemeName.GRAY100,
    )
    qtbot.addWidget(research_dialog)
    assert research_dialog.revision_table.rowCount() == 2
    assert research_dialog.snapshot.toPlainText().find("source_text") == -1
    assert research_dialog.comparison._comparison is not None


def test_research_vault_exposes_chronicle_without_source_editor(qtbot, database):
    catalog = CatalogService(database)
    record = catalog.create_research_record(
        title="Restricted history",
        risk_level=RiskLevel.PURE_MALICE,
        description="Documentation only.",
    )
    settings = SettingsRepository(database)
    page = ResearchVaultPage(
        catalog,
        ScriptFileService(catalog, database),
        database=database,
        settings=settings,
        theme_provider=lambda: ThemeName.GRAY100,
    )
    qtbot.addWidget(page)
    page.open_record(record.id)

    assert not page.chronicle_button.isHidden()
    assert page.chronicle_button.isEnabled()
    dialog = ChronicleDialog(
        database,
        catalog,
        HistoryRecordType.RESEARCH,
        record.id,
        settings,
        lambda: ThemeName.GRAY100,
    )
    qtbot.addWidget(dialog)
    revision = ChronicleService(database).list_revisions(HistoryRecordType.RESEARCH, record.id)[0]
    assert revision.creation_reason == RevisionReason.INITIAL.value
    assert not hasattr(page.editor, "source_text")


def test_script_library_chronicle_entry_point_opens_selected_record(qtbot, database, monkeypatch):
    settings = SettingsRepository(database)
    catalog = CatalogService(database)
    script = catalog.create_script(
        name="Library history entry",
        category_id=CategoryId.TEMPLATES.value,
        source_text="void setup() {}\n",
    )
    page = ScriptLibraryPage(settings, catalog, database, lambda: ThemeName.GRAY100)
    qtbot.addWidget(page)
    page.table.selectRow(0)
    editor = page.editor_workspace.open_script(script.id)
    editor.insertPlainText("unsaved")
    opened = {}

    def fake_exec(dialog):
        opened["record_id"] = dialog.record_id
        opened["record_type"] = dialog.record_type
        opened["allow_restore"] = dialog.allow_restore
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(ChronicleDialog, "exec", fake_exec)
    page.chronicle_button.click()

    assert opened == {
        "record_id": script.id,
        "record_type": HistoryRecordType.SCRIPT,
        "allow_restore": False,
    }
    assert editor.document().isModified()


def test_comparison_updates_live_theme_and_supports_keyboard_navigation(qtbot, database):
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    previous_palette, previous_styles = app.palette(), app.styleSheet()
    manager = ThemeManager()
    panel = ComparisonPanel(SettingsRepository(database), lambda: manager.selected_theme)
    qtbot.addWidget(panel)
    panel.show()
    panel.compare("same\nold\nend\n", "same\nnew\nend\n", before_label="r1", after_label="r2")
    try:
        for theme in (ThemeName.WHITE, ThemeName.GRAY10, ThemeName.GRAY90, ThemeName.GRAY100):
            manager.apply(theme, app)
            qtbot.waitUntil(
                lambda theme=theme: (
                    panel.before_table.item(1, 1).background().color()
                    == QColor(theme_tokens(theme)["modified-content"])
                )
            )
            marker = panel.before_table.item(1, 0)
            assert marker.text().startswith("±")
            assert marker.data(Qt.ItemDataRole.AccessibleTextRole) == "modified, line 2"
            assert not panel.grab().isNull()
        panel.mode.setCurrentIndex(panel.mode.findData("inline"))
        panel.next_difference.setFocus()
        qtbot.keyClick(panel.next_difference, Qt.Key.Key_Space)
        assert panel.inline.textCursor().block().text() == "- old"
        assert "+ new" in panel.inline.toPlainText()
    finally:
        app.setPalette(previous_palette)
        app.setStyleSheet(previous_styles)


def test_integrity_dashboard_cancels_running_worker_and_exports_result(
    qtbot, database, monkeypatch, tmp_path
):
    catalog = CatalogService(database)
    record = catalog.create_research_record(title="Dashboard fixture")
    dialog = ChronicleDialog(
        database,
        catalog,
        "research",
        record.id,
        SettingsRepository(database),
        lambda: ThemeName.GRAY100,
    )
    qtbot.addWidget(dialog)
    dialog.tabs.setCurrentIndex(dialog.tabs.count() - 1)
    dialog.show()
    started = Event()
    verify = IntegrityService.verify

    def verify_after_cancellation(service, cancel_event):
        started.set()
        assert cancel_event.wait(timeout=5)
        return verify(service, cancel_event)

    monkeypatch.setattr(IntegrityService, "verify", verify_after_cancellation)
    qtbot.keyClick(dialog.integrity_run, Qt.Key.Key_Space)
    qtbot.waitUntil(started.is_set)
    assert not dialog.integrity_run.isEnabled()
    qtbot.keyClick(dialog.integrity_cancel, Qt.Key.Key_Space)
    qtbot.waitUntil(dialog.integrity_run.isEnabled)
    assert dialog.integrity_status.text().startswith("Cancelled")
    assert dialog.integrity_findings.rowCount() >= 1
    destination = tmp_path / "integrity.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(destination), ""))
    qtbot.keyClick(dialog.integrity_export, Qt.Key.Key_Space)
    exported = destination.read_text()
    assert json.loads(exported)["cancelled"] is True
    assert record.id not in exported


def test_integrity_dashboard_copies_sanitized_summary_and_opens_affected_history(
    qtbot, database, monkeypatch
):
    catalog = CatalogService(database)
    record = catalog.create_research_record(title="Dashboard owner")
    affected = catalog.create_research_record(title="Affected documentation")
    dialog = ChronicleDialog(
        database,
        catalog,
        "research",
        record.id,
        SettingsRepository(database),
        lambda: ThemeName.GRAY100,
    )
    qtbot.addWidget(dialog)
    finding = IntegrityFinding(
        "research-metadata-checksum",
        IntegrityStatus.FAILURE,
        "Checksum did not match.",
        "research",
        affected.id,
        1,
    )
    dialog._integrity_completed(
        IntegrityReport(
            datetime.now(UTC), 0.5, {"script_revisions": 0, "research_revisions": 2}, (finding,)
        )
    )
    opened = []

    def capture_history(history):
        opened.append((history.record_id, history.allow_restore, history.tabs.currentWidget()))
        assert history.tabs.currentWidget() is history.snapshot
        assert history.snapshot.isReadOnly()
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(ChronicleDialog, "exec", capture_history)
    clipboard = QApplication.clipboard()
    previous_clipboard = clipboard.text()
    try:
        dialog.integrity_copy.click()
        copied = clipboard.text()
        assert json.loads(copied)["status"] == "failure"
        assert affected.id not in copied
    finally:
        clipboard.setText(previous_clipboard)
    dialog.integrity_findings.setCurrentCell(0, 0)
    assert dialog.integrity_open.isEnabled()
    dialog.integrity_open.click()
    assert [(record_id, restore) for record_id, restore, _ in opened] == [(affected.id, False)]


def test_audit_explorer_filters_pages_and_exports_sanitized_data(
    qtbot, database, monkeypatch, tmp_path
):
    with database.session_scope() as session:
        for index in range(105):
            session.add(
                AuditEvent(
                    event_type="record-modified",
                    event_category="Repository",
                    action="record-modified",
                    record_id=f"record-{index:03d}",
                    revision_id=f"revision-{index:03d}",
                    severity="info",
                    result="success",
                    details=json.dumps(
                        {
                            "record_id": f"record-{index:03d}",
                            "content": "private documentation",
                        }
                    ),
                )
            )
    page = AuditPage(database)
    qtbot.addWidget(page)
    assert page.table.rowCount() == 100
    assert page.next_page.isEnabled()

    page._next_page()
    assert page.table.rowCount() == 5
    page.query.setText("record-104")
    page.apply_filters()
    assert page.table.rowCount() == 1

    destination = tmp_path / "audit.json"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *_args, **_kwargs: (str(destination), "JSON (*.json)")),
    )
    page._export_page()
    exported = destination.read_text(encoding="utf-8")
    assert "private documentation" not in exported
    assert "record-104" not in exported
    assert len(json.loads(exported)) == 1

"""Tabbed editing, draft recovery, and session persistence for ordinary scripts."""

from __future__ import annotations

import difflib
import logging
from collections.abc import Callable
from datetime import UTC, datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from scarab.database.repositories import SettingsRepository
from scarab.models.catalog import ScriptRecord
from scarab.services.catalog import (
    CatalogError,
    CatalogService,
    RecordNotFoundError,
    RevisionConflictError,
    ScriptPolicyError,
)
from scarab.ui.editor import SourceEditor
from scarab.ui.themes.tokens import ThemeName

LOGGER = logging.getLogger(__name__)


class DraftRecoveryDialog(QDialog):
    def __init__(self, script: ScriptRecord, draft, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.choice = "later"
        conflict = draft.base_revision != script.current_revision
        self.setWindowTitle("Recover autosaved draft")
        self.setMinimumSize(760, 420)
        layout = QVBoxLayout(self)
        message = QLabel(
            "This draft is based on an older saved revision. "
            "Compare before choosing how to proceed."
            if conflict
            else "An autosaved draft is available. "
            "Choose whether to recover, compare, or discard it."
        )
        message.setWordWrap(True)
        layout.addWidget(message)
        comparison = QSplitter(Qt.Orientation.Horizontal)
        for heading, content in (
            ("Saved revision", script.source_text),
            ("Autosaved draft", draft.source_text),
        ):
            pane = QWidget()
            pane_layout = QVBoxLayout(pane)
            pane_layout.addWidget(QLabel(heading))
            editor = QPlainTextEdit(content)
            editor.setReadOnly(True)
            editor.setAccessibleName(heading)
            pane_layout.addWidget(editor)
            comparison.addWidget(pane)
        layout.addWidget(comparison, 1)
        self.diff_label = QLabel(
            "".join(
                difflib.unified_diff(
                    script.source_text.splitlines(),
                    draft.source_text.splitlines(),
                    fromfile="saved",
                    tofile="draft",
                    lineterm="",
                )
            )
        )
        self.diff_label.setVisible(False)
        self.diff_label.setWordWrap(True)
        layout.addWidget(self.diff_label)
        buttons = QDialogButtonBox()
        compare_button = buttons.addButton("Compare", QDialogButtonBox.ButtonRole.ActionRole)
        if not conflict:
            recover_button = buttons.addButton(
                "Recover draft", QDialogButtonBox.ButtonRole.AcceptRole
            )
            recover_button.clicked.connect(lambda: self._choose("recover"))
        else:
            keep_button = buttons.addButton(
                "Keep draft as working copy", QDialogButtonBox.ButtonRole.AcceptRole
            )
            keep_button.clicked.connect(lambda: self._choose("keep"))
        discard_button = buttons.addButton(
            "Discard draft", QDialogButtonBox.ButtonRole.DestructiveRole
        )
        later_button = buttons.addButton("Later", QDialogButtonBox.ButtonRole.RejectRole)
        compare_button.clicked.connect(self._show_comparison)
        discard_button.clicked.connect(lambda: self._choose("discard"))
        later_button.clicked.connect(lambda: self._choose("later"))
        layout.addWidget(buttons)

    def _show_comparison(self) -> None:
        self.diff_label.setVisible(True)

    def _choose(self, choice: str) -> None:
        self.choice = choice
        self.accept()


def _format_local_timestamp(value: datetime) -> str:
    aware = value.replace(tzinfo=UTC) if value.tzinfo is None else value
    return aware.astimezone().strftime("%Y-%m-%d %H:%M")


class RevisionHistoryDialog(QDialog):
    def __init__(
        self,
        catalog: CatalogService,
        script: ScriptRecord,
        *,
        allow_restore: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.catalog = catalog
        self.script = script
        self.restored: ScriptRecord | None = None
        self.revisions = catalog.list_revisions(script.id)
        self.setWindowTitle(f"Revision history — {script.name}")
        self.setMinimumSize(780, 520)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(len(self.revisions), 4)
        self.table.setHorizontalHeaderLabels(["Revision", "Created", "Summary", "Checksum"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAccessibleName("Read-only script revision history")
        for row, revision in enumerate(self.revisions):
            values = (
                str(revision.revision_number),
                _format_local_timestamp(revision.created_at),
                revision.change_summary,
                revision.content_checksum,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, revision.revision_number)
                self.table.setItem(row, column, item)
        self.table.itemSelectionChanged.connect(self._show_selected_revision)
        layout.addWidget(self.table)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setAccessibleName("Read-only revision preview or comparison")
        layout.addWidget(self.preview, 1)
        controls = QHBoxLayout()
        compare_button = QPushButton("Compare selected")
        compare_button.clicked.connect(self._compare_selected)
        controls.addWidget(compare_button)
        self.restore_button = QPushButton("Restore selected revision")
        self.restore_button.setEnabled(allow_restore)
        self.restore_button.setToolTip(
            "Save or discard current changes before restoring a revision."
            if not allow_restore
            else "Restoring creates a new revision and keeps existing history."
        )
        self.restore_button.clicked.connect(self._restore_selected)
        controls.addWidget(self.restore_button)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        controls.addWidget(close)
        layout.addLayout(controls)

    def _selected_revisions(self) -> list[int]:
        values = {
            int(item.data(Qt.ItemDataRole.UserRole))
            for item in self.table.selectedItems()
            if item.column() == 0
        }
        return sorted(values)

    def _show_selected_revision(self) -> None:
        selected = self._selected_revisions()
        if len(selected) != 1:
            return
        revision = next(item for item in self.revisions if item.revision_number == selected[0])
        self.preview.setPlainText(revision.source_snapshot)

    def _compare_selected(self) -> None:
        selected = self._selected_revisions()
        if len(selected) != 2:
            QMessageBox.information(self, "Compare revisions", "Select exactly two revisions.")
            return
        try:
            self.preview.setPlainText(
                self.catalog.compare_revisions(self.script.id, selected[0], selected[1])
            )
        except CatalogError as error:
            QMessageBox.warning(self, "Comparison failed", str(error))

    def _restore_selected(self) -> None:
        selected = self._selected_revisions()
        if len(selected) != 1:
            QMessageBox.information(self, "Restore revision", "Select one revision to restore.")
            return
        revision_number = selected[0]
        if (
            QMessageBox.question(
                self,
                "Restore revision",
                f"Restore revision {revision_number}? "
                "This creates a new revision and keeps history.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            self.restored = self.catalog.restore_revision(self.script.id, revision_number)
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Restore failed", str(error))
            return
        self.accept()


class EditorWorkspace(QWidget):
    """Owns editor tabs, per-record dirty state, autosave, and session restoration."""

    active_editor_changed = Signal(object)

    def __init__(
        self,
        catalog: CatalogService,
        settings: SettingsRepository,
        theme_provider: Callable[[], ThemeName],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.catalog = catalog
        self.settings = settings
        self._theme_provider = theme_provider
        self._editors: dict[str, SourceEditor] = {}
        self._scripts: dict[str, ScriptRecord] = {}
        self._draft_conflicts: set[str] = set()
        self._restoring = False
        self._session_timer = QTimer(self)
        self._session_timer.setSingleShot(True)
        self._session_timer.timeout.connect(self._persist_session)

        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.setAccessibleName("Open script editor tabs")
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._active_tab_changed)

        self.status = QLabel("No script open")
        self.status.setObjectName("secondaryText")
        self.status.setAccessibleName("Editor cursor and autosave status")
        save_button = QPushButton("Save")
        save_button.clicked.connect(self.save_current)
        save_button.setAccessibleName("Save current script")
        save_all_button = QPushButton("Save all")
        save_all_button.clicked.connect(self.save_all)
        save_all_button.setAccessibleName("Save all open scripts")
        close_all_button = QPushButton("Close all")
        close_all_button.clicked.connect(self.close_all_tabs)
        close_all_button.setAccessibleName("Close all editor tabs")
        bar = QHBoxLayout()
        bar.addWidget(self.status, 1)
        bar.addWidget(save_button)
        bar.addWidget(save_all_button)
        bar.addWidget(close_all_button)
        history_button = QPushButton("Revision history")
        history_button.clicked.connect(self.show_revision_history)
        history_button.setAccessibleName("Open read-only revision history")
        bar.addWidget(history_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(bar)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.timeout.connect(self.autosave_modified)
        self._configure_autosave()
        if bool(self.settings.get("editor.restore_session", True)):
            QTimer.singleShot(0, self.restore_session)

    @property
    def current_editor(self) -> SourceEditor | None:
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, SourceEditor) else None

    def open_script(self, identifier: str) -> SourceEditor:
        if identifier in self._editors:
            self.tabs.setCurrentWidget(self._editors[identifier])
            return self._editors[identifier]
        script = self.catalog.get_script(identifier)
        if script is None:
            raise RecordNotFoundError(f"Script record {identifier} was not found.")
        if script.deleted_at is not None or script.is_archived:
            raise ScriptPolicyError("Restore or unarchive the record before opening it.")
        if script.risk_level == 5 or script.category.restricted:
            raise ScriptPolicyError(
                "Restricted research is documentation-only and cannot open in the source editor."
            )

        source_text = script.source_text
        draft = self.catalog.get_draft(identifier)
        if draft is not None:
            dialog = DraftRecoveryDialog(script, draft, self)
            dialog.exec()
            if dialog.choice == "recover":
                try:
                    script = self.catalog.recover_draft(identifier)
                    source_text = script.source_text
                except (RevisionConflictError, ValueError) as error:
                    QMessageBox.warning(self, "Draft recovery failed", str(error))
            elif dialog.choice == "keep":
                self._draft_conflicts.add(identifier)
                source_text = draft.source_text
            elif dialog.choice == "discard":
                self.catalog.discard_draft(identifier)
            elif draft.base_revision != script.current_revision:
                self._draft_conflicts.add(identifier)
        editor = self._create_editor(script, source_text)
        editor.document().setModified(source_text != script.source_text)
        return editor

    def save_current(self) -> bool:
        editor = self.current_editor
        if editor is None:
            return True
        return self._save_editor(editor)

    def save_all(self) -> bool:
        return all(self._save_editor(editor) for editor in tuple(self._editors.values()))

    def close_current_tab(self) -> bool:
        index = self.tabs.currentIndex()
        return True if index < 0 else self.close_tab(index)

    def close_tab(self, index: int) -> bool:
        editor = self.tabs.widget(index)
        if not isinstance(editor, SourceEditor):
            return True
        identifier = self._identifier(editor)
        if not self._confirm_close(editor):
            return False
        self.tabs.removeTab(index)
        self._editors.pop(identifier, None)
        self._scripts.pop(identifier, None)
        self._draft_conflicts.discard(identifier)
        editor.deleteLater()
        self._save_session()
        self._active_tab_changed(self.tabs.currentIndex())
        return True

    def close_all_tabs(self) -> bool:
        return all(self.close_tab(index) for index in reversed(range(self.tabs.count())))

    def close_other_tabs(self) -> bool:
        current = self.tabs.currentWidget()
        for index in reversed(range(self.tabs.count())):
            if self.tabs.widget(index) is not current and not self.close_tab(index):
                return False
        return True

    def prepare_close(self) -> bool:
        if not self.close_all_tabs():
            return False
        self._persist_session()
        return True

    def apply_theme(self, theme: ThemeName) -> None:
        for editor in self._editors.values():
            editor.set_theme(theme)

    def apply_preferences(self) -> None:
        preferences = self._editor_preferences()
        for editor in self._editors.values():
            editor.set_editor_preferences(**preferences)
        self._configure_autosave()

    def has_unsaved_changes(self, identifier: str) -> bool:
        editor = self._editors.get(identifier)
        return editor is not None and editor.document().isModified()

    def refresh_record(self, identifier: str, *, reload_source: bool = False) -> None:
        editor = self._editors.get(identifier)
        if editor is None:
            return
        record = self.catalog.get_script(identifier)
        if record is None:
            return
        self._scripts[identifier] = record
        if reload_source and not editor.document().isModified():
            editor.set_document_text(record.source_text)
        self._update_tab_title(editor, editor.document().isModified())

    def autosave_modified(self) -> None:
        if not bool(self.settings.get("editor.autosave_enabled", True)):
            return
        for identifier, editor in tuple(self._editors.items()):
            if not editor.document().isModified() or identifier in self._draft_conflicts:
                continue
            script = self._scripts[identifier]
            try:
                self.catalog.save_draft(
                    identifier,
                    source_text=editor.toPlainText(),
                    base_revision=script.current_revision,
                    metadata=self._metadata(script),
                )
            except (CatalogError, SQLAlchemyError, ValueError) as error:
                LOGGER.exception("Could not autosave script draft %s", identifier)
                self.status.setText(f"Autosave failed: {error}")
                continue
            timestamp = datetime.now(UTC).astimezone().strftime("%H:%M:%S")
            self.status.setText(f"Draft autosaved at {timestamp}")
        self._save_session()

    def restore_session(self) -> None:
        if self._restoring:
            return
        self._restoring = True
        saved = self.settings.get("editor.session", [])
        if not isinstance(saved, list):
            self._restoring = False
            return
        for item in saved:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                continue
            try:
                editor = self.open_script(item["id"])
            except (RecordNotFoundError, ScriptPolicyError) as error:
                LOGGER.info("Skipping unavailable editor session record: %s", error)
                continue
            line = item.get("line")
            if isinstance(line, int):
                editor.go_to_line(line)
            column = item.get("column")
            if isinstance(column, int) and column > 1:
                cursor = editor.textCursor()
                cursor.movePosition(cursor.MoveOperation.StartOfBlock)
                cursor.movePosition(
                    cursor.MoveOperation.Right, cursor.MoveMode.MoveAnchor, column - 1
                )
                editor.setTextCursor(cursor)
            scroll = item.get("scroll")
            if isinstance(scroll, int):
                editor.verticalScrollBar().setValue(scroll)
        self._restoring = False
        self._save_session()

    def find_next(self, search: str, *, case_sensitive: bool = False) -> bool:
        editor = self.current_editor
        return editor.find_next(search, case_sensitive=case_sensitive) if editor else False

    def replace_current(self, search: str, replacement: str) -> bool:
        editor = self.current_editor
        return editor.replace_current(search, replacement) if editor else False

    def replace_all(self, search: str, replacement: str) -> int:
        editor = self.current_editor
        return editor.replace_all(search, replacement) if editor else 0

    def go_to_line(self, line: int) -> bool:
        editor = self.current_editor
        return editor.go_to_line(line) if editor else False

    def show_revision_history(self) -> None:
        editor = self.current_editor
        if editor is None:
            return
        identifier = self._identifier(editor)
        script = self.catalog.get_script(identifier)
        if script is None:
            QMessageBox.warning(self, "Revision history", "The selected record no longer exists.")
            return
        dialog = RevisionHistoryDialog(
            self.catalog,
            script,
            allow_restore=not editor.document().isModified(),
            parent=self,
        )
        if dialog.exec() and dialog.restored is not None:
            self._scripts[identifier] = dialog.restored
            editor.set_document_text(dialog.restored.source_text)
            self._update_tab_title(editor, False)
            self.status.setText("Revision restored as a new revision")

    def _create_editor(self, script: ScriptRecord, source_text: str) -> SourceEditor:
        editor = SourceEditor(theme=self._theme_provider(), **self._editor_preferences())
        editor.set_document_text(source_text)
        editor.document().modificationChanged.connect(
            lambda changed, item=editor: self._update_tab_title(item, changed)
        )
        editor.cursor_position_changed.connect(
            lambda _line, _column, item=editor: self._update_position(item)
        )
        self._editors[script.id] = editor
        self._scripts[script.id] = script
        self.tabs.addTab(editor, script.name)
        self.tabs.setCurrentWidget(editor)
        self.catalog.mark_opened(script.id)
        self._save_session()
        return editor

    def _save_editor(self, editor: SourceEditor) -> bool:
        identifier = self._identifier(editor)
        baseline = self._scripts[identifier]
        try:
            current = self.catalog.get_script(identifier)
            if current is None:
                raise RecordNotFoundError(f"Script record {identifier} was not found.")
            if current.current_revision != baseline.current_revision:
                QMessageBox.warning(
                    self,
                    "Save conflict",
                    "This record changed after it was opened. Your editor contents were kept; "
                    "compare or reopen before saving.",
                )
                return False
            updated = self.catalog.update_script(
                identifier,
                name=current.name,
                description=current.description,
                category_id=current.category_id,
                platform=current.platform,
                language=current.language,
                source_text=editor.toPlainText(),
                risk_level=current.risk_level,
                review_status=current.review_status,
                notes=current.notes,
                author=current.author,
                tag_ids=[tag.id for tag in current.tags],
                change_summary="Saved from source editor",
            )
            self.catalog.discard_draft(identifier)
        except (CatalogError, SQLAlchemyError, ValueError) as error:
            LOGGER.exception("Could not save script %s", identifier)
            QMessageBox.warning(self, "Save failed", str(error))
            return False
        self._scripts[identifier] = updated
        self._draft_conflicts.discard(identifier)
        editor.document().setModified(False)
        self._update_tab_title(editor, False)
        self.status.setText("Saved")
        return True

    def _confirm_close(self, editor: SourceEditor) -> bool:
        if not editor.document().isModified():
            return True
        identifier = self._identifier(editor)
        box = QMessageBox(self)
        box.setWindowTitle("Unsaved script changes")
        box.setText(
            f'Save the changes to "{self._scripts[identifier].name}" before closing this tab?'
        )
        save_button = box.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        draft_button = box.addButton("Keep draft", QMessageBox.ButtonRole.ActionRole)
        discard_button = box.addButton("Discard changes", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(save_button)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save_button:
            return self._save_editor(editor)
        if clicked is draft_button:
            return self._save_draft_now(identifier, editor)
        if clicked is discard_button:
            self.catalog.discard_draft(identifier)
            return True
        return False

    def _save_draft_now(self, identifier: str, editor: SourceEditor) -> bool:
        script = self._scripts[identifier]
        try:
            self.catalog.save_draft(
                identifier,
                source_text=editor.toPlainText(),
                base_revision=script.current_revision,
                metadata=self._metadata(script),
            )
        except (CatalogError, SQLAlchemyError, ValueError) as error:
            LOGGER.exception("Could not preserve script draft %s", identifier)
            QMessageBox.warning(self, "Draft save failed", str(error))
            return False
        return True

    @staticmethod
    def _metadata(script: ScriptRecord) -> dict[str, object]:
        return {
            "name": script.name,
            "description": script.description,
            "category_id": script.category_id,
            "category_name": script.category.name,
            "platform": script.platform,
            "language": script.language,
            "risk_level": script.risk_level,
            "review_status": script.review_status,
            "is_favorite": script.is_favorite,
            "author": script.author,
            "notes": script.notes,
            "tag_ids": [tag.id for tag in script.tags],
            "tags": [tag.normalized_name for tag in script.tags],
        }

    def _identifier(self, editor: SourceEditor) -> str:
        for identifier, current in self._editors.items():
            if current is editor:
                return identifier
        raise RecordNotFoundError("The editor tab has no associated script record.")

    def _update_tab_title(self, editor: SourceEditor, modified: bool) -> None:
        try:
            identifier = self._identifier(editor)
        except RecordNotFoundError:
            return
        index = self.tabs.indexOf(editor)
        if index < 0:
            return
        name = self._scripts[identifier].name
        self.tabs.setTabText(index, f"{name} *" if modified else name)

    def _update_position(self, editor: SourceEditor) -> None:
        if editor is not self.current_editor:
            return
        line, column = editor.cursor_position()
        draft = " · draft conflict" if self._identifier(editor) in self._draft_conflicts else ""
        self.status.setText(f"Line {line}, Column {column}{draft}")

    def _active_tab_changed(self, index: int) -> None:
        editor = self.tabs.widget(index) if index >= 0 else None
        self.active_editor_changed.emit(editor if isinstance(editor, SourceEditor) else None)
        if isinstance(editor, SourceEditor):
            self._update_position(editor)
        else:
            self.status.setText("No script open")
        self._save_session()

    def _save_session(self) -> None:
        if self._restoring:
            return
        self._session_timer.start(500)

    def _persist_session(self) -> None:
        if self._restoring:
            return
        session = []
        for identifier, editor in self._editors.items():
            line, column = editor.cursor_position()
            session.append(
                {
                    "id": identifier,
                    "line": line,
                    "column": column,
                    "scroll": editor.verticalScrollBar().value(),
                }
            )
        self.settings.set("editor.session", session)

    def _configure_autosave(self) -> None:
        self._autosave_timer.stop()
        if not bool(self.settings.get("editor.autosave_enabled", True)):
            return
        interval = int(self.settings.get("editor.autosave_interval_seconds", 30))
        interval = min(3600, max(5, interval))
        self._autosave_timer.start(interval * 1000)

    def _editor_preferences(self) -> dict[str, object]:
        return {
            "font_size": int(self.settings.get("editor.font_size", 14)),
            "indentation_width": int(self.settings.get("editor.indentation_width", 4)),
            "use_tabs": bool(self.settings.get("editor.use_tabs", False)),
            "auto_indent": bool(self.settings.get("editor.auto_indent", True)),
            "line_wrapping": bool(self.settings.get("editor.line_wrapping", False)),
            "show_line_numbers": bool(self.settings.get("editor.show_line_numbers", True)),
            "highlight_current_line": bool(
                self.settings.get("editor.highlight_current_line", True)
            ),
            "show_whitespace": bool(self.settings.get("editor.show_whitespace", False)),
        }

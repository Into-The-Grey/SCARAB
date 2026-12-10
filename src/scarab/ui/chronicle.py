"""Native Qt revision history, comparison, and integrity workspace."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from threading import Event

from PySide6.QtCore import QEvent, QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPalette, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.models.catalog import ScriptRecord, ScriptRevisionRecord
from scarab.models.chronicle import RevisionAnnotationRecord
from scarab.models.research import ResearchRecord, ResearchRevisionRecord
from scarab.services.catalog import CatalogError, CatalogService
from scarab.services.chronicle import ChronicleService, HistoryRecordType
from scarab.services.comparison import (
    ComparisonOptions,
    ComparisonStats,
    DifferenceKind,
    DiffRow,
    TextComparison,
    collapse_unchanged,
    compare_metadata,
    compare_text,
)
from scarab.services.integrity import IntegrityReport, IntegrityService
from scarab.ui.themes.tokens import ThemeName, theme_tokens
from scarab.ui.themes.typography import code_font

DIFF_KIND_ROLE = Qt.ItemDataRole.UserRole + 1
DIFF_SPANS_ROLE = Qt.ItemDataRole.UserRole + 2
REVISION_ID_ROLE = Qt.ItemDataRole.UserRole
DIFF_BACKGROUNDS = {
    DifferenceKind.ADDED.value: "added-content",
    DifferenceKind.REMOVED.value: "removed-content",
    DifferenceKind.MODIFIED.value: "modified-content",
    DifferenceKind.COLLAPSED.value: "historical-snapshot",
    DifferenceKind.UNCHANGED.value: "unchanged-content",
}


class DifferenceTextDelegate(QStyledItemDelegate):
    def __init__(
        self, theme_provider: Callable[[], ThemeName], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._theme_provider = theme_provider

    def paint(self, painter: QPainter, option, index) -> None:
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        spans = index.data(DIFF_SPANS_ROLE) or ()
        view_option = option.__class__(option)
        self.initStyleOption(view_option, index)
        view_option.text = ""
        widget = option.widget
        if widget is not None:
            widget.style().drawControl(
                QStyle.ControlElement.CE_ItemViewItem, view_option, painter, widget
            )
        else:
            super().paint(painter, option, index)
            return
        if not text:
            return
        painter.save()
        painter.setFont(option.font)
        metrics = option.fontMetrics
        rect = option.rect.adjusted(6, 0, -6, 0)
        baseline = rect.top() + (rect.height() - metrics.height()) // 2 + metrics.ascent()
        foreground = option.palette.color(QPalette.ColorRole.Text)
        tokens = theme_tokens(self._theme_provider())
        bounds = {0, len(text)}
        for start, end in spans:
            bounds.update((max(0, min(len(text), start)), max(0, min(len(text), end))))
        points = sorted(bounds)
        x = rect.left()
        for start, end in zip(points, points[1:], strict=False):
            segment = text[start:end]
            changed = any(span_start < end and span_end > start for span_start, span_end in spans)
            width = metrics.horizontalAdvance(segment)
            if changed:
                painter.fillRect(
                    x,
                    option.rect.top() + 2,
                    width,
                    option.rect.height() - 4,
                    QColor(tokens["character-difference"]),
                )
            painter.setPen(foreground)
            painter.drawText(x, baseline, segment)
            x += width
        painter.restore()


class ComparisonPanel(QWidget):
    def __init__(
        self,
        settings: SettingsRepository,
        theme_provider: Callable[[], ThemeName],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._theme_provider = theme_provider
        self._comparison: TextComparison | None = None
        self._rows: tuple[DiffRow, ...] = ()
        self._difference_rows: list[int] = []
        self._inline_difference_blocks: list[int] = []
        self._difference_index = -1
        self._collapsed = False
        self._before_text = ""
        self._after_text = ""
        self._before_label = "Earlier revision"
        self._after_label = "Later revision"
        self._horizontal_scroll_connected = False

        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItem("Side-by-side", "side-by-side")
        self.mode.addItem("Inline", "inline")
        self.mode.setAccessibleName("Comparison presentation mode")
        self.mode.setCurrentIndex(
            max(
                0,
                self.mode.findData(settings.get("chronicle.comparison_mode", "side-by-side")),
            )
        )
        self.context = QSpinBox()
        self.context.setRange(0, 100)
        self.context.setPrefix("Context: ")
        self.context.setValue(int(settings.get("chronicle.context_lines", 3)))
        self.context.setAccessibleName("Comparison context lines")
        self.ignore_whitespace = QCheckBox("Ignore whitespace")
        self.ignore_whitespace.setChecked(bool(settings.get("chronicle.ignore_whitespace", False)))
        self.ignore_case = QCheckBox("Ignore case")
        self.ignore_case.setChecked(bool(settings.get("chronicle.ignore_case", False)))
        self.highlight_characters = QCheckBox("Character changes")
        self.highlight_characters.setChecked(
            bool(settings.get("chronicle.character_highlighting", True))
        )
        self.collapse = QCheckBox("Collapse unchanged")
        self.collapse.setChecked(bool(settings.get("chronicle.collapse_unchanged", False)))
        self.sync_horizontal = QCheckBox("Sync horizontal scrolling")
        self.sync_horizontal.setChecked(bool(settings.get("chronicle.sync_horizontal", False)))
        for widget in (
            self.mode,
            self.context,
            self.ignore_whitespace,
            self.ignore_case,
            self.highlight_characters,
            self.collapse,
            self.sync_horizontal,
        ):
            controls.addWidget(widget)
        layout.addLayout(controls)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search displayed comparison")
        self.search.setAccessibleName("Search displayed comparison")
        self.search.returnPressed.connect(self._find_next)
        controls.addWidget(self.search)
        self.search_button = QPushButton("Find")
        self.search_button.clicked.connect(self._find_next)
        controls.addWidget(self.search_button)

        self.revision_label = QLabel("Select two revisions to compare.")
        self.revision_label.setWordWrap(True)
        layout.addWidget(self.revision_label)
        self.stack = QStackedWidget()
        self.side_by_side = QSplitter(Qt.Orientation.Horizontal)
        self.before_table = self._create_diff_table("Earlier historical snapshot")
        self.after_table = self._create_diff_table("Later historical snapshot")
        comparison_font = code_font(int(settings.get("chronicle.font_size", 13)))
        self.before_table.setFont(comparison_font)
        self.after_table.setFont(comparison_font)
        self.side_by_side.addWidget(self.before_table)
        self.side_by_side.addWidget(self.after_table)
        self.before_table.verticalScrollBar().valueChanged.connect(
            self.after_table.verticalScrollBar().setValue
        )
        self.after_table.verticalScrollBar().valueChanged.connect(
            self.before_table.verticalScrollBar().setValue
        )
        self.side_by_side.setStretchFactor(0, 1)
        self.side_by_side.setStretchFactor(1, 1)
        self.side_by_side.setSizes([500, 500])
        self.inline = QPlainTextEdit()
        self.inline.setReadOnly(True)
        self.inline.setAccessibleName("Read-only inline historical comparison")
        self.inline.setFont(comparison_font)
        self.stack.addWidget(self.side_by_side)
        self.stack.addWidget(self.inline)
        layout.addWidget(self.stack, 1)
        navigation = QHBoxLayout()
        self.first_difference = QPushButton("First difference")
        self.previous_difference = QPushButton("Previous difference")
        self.difference_position = QLabel("No differences")
        self.next_difference = QPushButton("Next difference")
        self.last_difference = QPushButton("Last difference")
        for button in (
            self.first_difference,
            self.previous_difference,
            self.next_difference,
            self.last_difference,
        ):
            navigation.addWidget(button)
        navigation.insertWidget(2, self.difference_position)
        layout.addLayout(navigation)
        self.first_difference.clicked.connect(lambda: self._navigate_difference("first"))
        self.previous_difference.clicked.connect(lambda: self._navigate_difference("previous"))
        self.next_difference.clicked.connect(lambda: self._navigate_difference("next"))
        self.last_difference.clicked.connect(lambda: self._navigate_difference("last"))
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.context.valueChanged.connect(self._save_preferences)
        self.ignore_whitespace.toggled.connect(self._save_preferences)
        self.ignore_case.toggled.connect(self._save_preferences)
        self.highlight_characters.toggled.connect(self._save_preferences)
        self.collapse.toggled.connect(self._collapse_changed)
        self.sync_horizontal.toggled.connect(self._sync_horizontal)
        self._sync_horizontal(self.sync_horizontal.isChecked())
        for key, action in (
            ("F7", "next"),
            ("Shift+F7", "previous"),
        ):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(
                lambda direction=action: self._navigate_difference(direction)
            )
        find = QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self)
        find.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        find.activated.connect(self.search.setFocus)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() != QEvent.Type.PaletteChange or not hasattr(self, "after_table"):
            return
        tokens = theme_tokens(self._theme_provider())
        for table in (self.before_table, self.after_table):
            for row in range(table.rowCount()):
                for column in range(2):
                    item = table.item(row, column)
                    if item is not None:
                        item.setBackground(
                            QColor(tokens[DIFF_BACKGROUNDS[item.data(DIFF_KIND_ROLE)]])
                        )

    def _create_diff_table(self, accessible_name: str) -> QTableWidget:
        table = QTableWidget(0, 2, self)
        table.setHorizontalHeaderLabels(["Line", "Historical content"])
        table.setAccessibleName(accessible_name)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setWordWrap(False)
        table.setFont(code_font())
        table.setItemDelegateForColumn(1, DifferenceTextDelegate(self._theme_provider, table))
        table.setColumnWidth(0, 82)
        table.horizontalHeader().setStretchLastSection(True)
        table.cellClicked.connect(self._expand_collapsed)
        table.cellActivated.connect(self._expand_collapsed)
        return table

    def compare(
        self,
        before_text: str,
        after_text: str,
        *,
        before_label: str,
        after_label: str,
        options: ComparisonOptions | None = None,
    ) -> TextComparison:
        comparison_options = options or ComparisonOptions(
            context_lines=self.context.value(),
            ignore_whitespace=self.ignore_whitespace.isChecked(),
            ignore_case=self.ignore_case.isChecked(),
            highlight_characters=self.highlight_characters.isChecked(),
        )
        self._comparison = compare_text(before_text, after_text, comparison_options)
        self._before_text = before_text
        self._after_text = after_text
        self._before_label = before_label
        self._after_label = after_label
        self._rows = self._comparison.rows
        self._collapsed = self.collapse.isChecked()
        display_rows = (
            collapse_unchanged(self._rows, comparison_options.context_lines)
            if self._collapsed
            else self._rows
        )
        self._populate_table(self.before_table, display_rows, "before")
        self._populate_table(self.after_table, display_rows, "after")
        self.inline.setPlainText(self._comparison.inline_text)
        self.revision_label.setText(
            f"{before_label} → {after_label}    {self._stats_summary(self._comparison.stats)}"
        )
        self._difference_rows = [
            index
            for index, row in enumerate(display_rows)
            if row.kind not in {DifferenceKind.UNCHANGED, DifferenceKind.COLLAPSED}
        ]
        self._inline_difference_blocks = []
        block = 0
        for row in self._rows:
            if row.kind is not DifferenceKind.UNCHANGED:
                self._inline_difference_blocks.append(block)
            block += 2 if row.kind is DifferenceKind.MODIFIED else 1
        self._difference_index = -1
        self._update_difference_label()
        self._mode_changed()
        return self._comparison

    def clear_comparison(self) -> None:
        self._comparison = None
        self._rows = ()
        self._difference_rows = []
        self._inline_difference_blocks = []
        self._difference_index = -1
        self.before_table.setRowCount(0)
        self.after_table.setRowCount(0)
        self.inline.clear()
        self.revision_label.setText("Select two revisions to compare.")
        self._update_difference_label()

    def _populate_table(self, table: QTableWidget, rows: tuple[DiffRow, ...], side: str) -> None:
        table.setRowCount(len(rows))
        tokens = theme_tokens(self._theme_provider())
        for row_number, row in enumerate(rows):
            if row.kind is DifferenceKind.COLLAPSED:
                line_number = "…"
                content = f"… {row.collapsed_count} unchanged lines — select to expand …"
                marker = "…"
                spans: tuple[tuple[int, int], ...] = ()
            elif side == "before":
                line_number = str(row.old_line_number) if row.old_line_number else "·"
                content = row.old_text or ""
                marker = (
                    "−"
                    if row.kind is DifferenceKind.REMOVED
                    else "±"
                    if row.kind is DifferenceKind.MODIFIED
                    else " "
                )
                spans = row.old_changed_spans
            else:
                line_number = str(row.new_line_number) if row.new_line_number else "·"
                content = row.new_text or ""
                marker = (
                    "+"
                    if row.kind is DifferenceKind.ADDED
                    else "±"
                    if row.kind is DifferenceKind.MODIFIED
                    else " "
                )
                spans = row.new_changed_spans
            kind_name = row.kind.value
            line_item = QTableWidgetItem(f"{marker} {line_number}")
            text_item = QTableWidgetItem(content)
            line_item.setData(DIFF_KIND_ROLE, kind_name)
            text_item.setData(DIFF_KIND_ROLE, kind_name)
            text_item.setData(DIFF_SPANS_ROLE, spans)
            line_item.setData(
                Qt.ItemDataRole.AccessibleTextRole, f"{kind_name}, line {line_number}"
            )
            background = QColor(tokens[DIFF_BACKGROUNDS[kind_name]])
            line_item.setBackground(background)
            text_item.setBackground(background)
            table.setItem(row_number, 0, line_item)
            table.setItem(row_number, 1, text_item)
            table.setRowHeight(row_number, 25)

    def _expand_collapsed(self, row: int, _column: int) -> None:
        item = self.before_table.item(row, 0)
        if item is not None and item.data(DIFF_KIND_ROLE) == DifferenceKind.COLLAPSED.value:
            self.collapse.setChecked(False)

    def _rerender_current(self) -> None:
        if self._comparison is None:
            return
        self.compare(
            self._before_text,
            self._after_text,
            before_label=self._before_label,
            after_label=self._after_label,
        )

    def _mode_changed(self, *_args) -> None:
        self.stack.setCurrentIndex(0 if self.mode.currentData() == "side-by-side" else 1)
        self._settings.set("chronicle.comparison_mode", self.mode.currentData())

    def _save_preferences(self, *_args) -> None:
        self._settings.set("chronicle.context_lines", self.context.value())
        self._settings.set("chronicle.ignore_whitespace", self.ignore_whitespace.isChecked())
        self._settings.set("chronicle.ignore_case", self.ignore_case.isChecked())
        self._settings.set(
            "chronicle.character_highlighting", self.highlight_characters.isChecked()
        )
        if self._comparison is not None:
            self._rerender_current()

    def _collapse_changed(self, value: bool) -> None:
        self._settings.set("chronicle.collapse_unchanged", value)
        if self._comparison is not None:
            self._rerender_current()

    def _sync_horizontal(self, enabled: bool) -> None:
        first = self.before_table.horizontalScrollBar()
        second = self.after_table.horizontalScrollBar()
        if enabled and not self._horizontal_scroll_connected:
            first.valueChanged.connect(second.setValue)
            second.valueChanged.connect(first.setValue)
            self._horizontal_scroll_connected = True
        elif not enabled and self._horizontal_scroll_connected:
            first.valueChanged.disconnect(second.setValue)
            second.valueChanged.disconnect(first.setValue)
            self._horizontal_scroll_connected = False

    def _navigate_difference(self, direction: str) -> None:
        if not self._difference_rows:
            return
        if direction == "first":
            self._difference_index = 0
        elif direction == "last":
            self._difference_index = len(self._difference_rows) - 1
        elif direction == "previous":
            self._difference_index = (
                len(self._difference_rows) - 1
                if self._difference_index <= 0
                else self._difference_index - 1
            )
        else:
            self._difference_index = (
                0
                if self._difference_index >= len(self._difference_rows) - 1
                else self._difference_index + 1
            )
        row = self._difference_rows[self._difference_index]
        self.before_table.selectRow(row)
        self.after_table.selectRow(row)
        self.before_table.scrollToItem(self.before_table.item(row, 1))
        self.after_table.scrollToItem(self.after_table.item(row, 1))
        block = self.inline.document().findBlockByNumber(
            self._inline_difference_blocks[self._difference_index]
        )
        self.inline.setTextCursor(QTextCursor(block))
        self.inline.ensureCursorVisible()
        self._update_difference_label()

    def _update_difference_label(self) -> None:
        if not self._difference_rows:
            self.difference_position.setText("No differences")
        elif self._difference_index < 0:
            self.difference_position.setText(f"{len(self._difference_rows)} differences")
        else:
            self.difference_position.setText(
                f"Difference {self._difference_index + 1} of {len(self._difference_rows)}"
            )

    def _find_next(self) -> None:
        query = self.search.text()
        if not query:
            return
        if self.stack.currentWidget() is self.inline:
            found = self.inline.find(query)
            if not found:
                self.inline.moveCursor(QTextCursor.MoveOperation.Start)
                self.inline.find(query)
        else:
            current = (
                self._difference_rows[self._difference_index] if self._difference_index >= 0 else -1
            )
            count = self.before_table.rowCount()
            for offset in range(1, count + 1):
                row = (current + offset) % count
                if (
                    query.casefold()
                    in " ".join(
                        str(self.before_table.item(row, column).text())
                        + " "
                        + str(self.after_table.item(row, column).text())
                        for column in range(2)
                    ).casefold()
                ):
                    self.before_table.selectRow(row)
                    self.after_table.selectRow(row)
                    break

    @staticmethod
    def _stats_summary(stats: ComparisonStats) -> str:
        summary = (
            f"+{stats.added_lines} −{stats.removed_lines} "
            f"~{stats.modified_lines} unchanged {stats.unchanged_lines}; "
            f"{stats.old_lines} → {stats.new_lines} lines; "
            f"{stats.old_characters} → {stats.new_characters} characters "
            f"({stats.character_difference:+}); "
            f"{stats.old_utf8_bytes} → {stats.new_utf8_bytes} UTF-8 bytes "
            f"({stats.byte_difference:+}); "
            f"{stats.empty_line_changes} empty-line, "
            f"{stats.whitespace_only_changes} whitespace-only"
        )
        if stats.eof_newline_changed:
            summary += "; final newline changed"
        if stats.line_ending_changed:
            summary += "; line-ending style changed"
        return summary


class _IntegritySignals(QObject):
    completed = Signal(object)
    failed = Signal(str)


class _IntegrityWorker(QRunnable):
    def __init__(self, service: IntegrityService, cancel_event: Event) -> None:
        super().__init__()
        self.service = service
        self.cancel_event = cancel_event
        self.signals = _IntegritySignals()

    def run(self) -> None:
        try:
            self.signals.completed.emit(self.service.verify(self.cancel_event))
        except (SQLAlchemyError, OSError, ValueError) as error:
            self.signals.failed.emit(str(error))


class ChronicleDialog(QDialog):
    def __init__(
        self,
        database: DatabaseManager,
        catalog: CatalogService,
        record_type: HistoryRecordType | str,
        record_id: str,
        settings: SettingsRepository,
        theme_provider: Callable[[], ThemeName],
        parent: QWidget | None = None,
        *,
        allow_restore: bool = True,
    ) -> None:
        super().__init__(parent)
        self.database = database
        self.catalog = catalog
        self.chronicle = ChronicleService(database)
        self.settings = settings
        self.theme_provider = theme_provider
        self.record_type = HistoryRecordType(record_type)
        self.record_id = record_id
        self.allow_restore = allow_restore
        self.record: ScriptRecord | ResearchRecord | None = (
            catalog.get_script(record_id)
            if self.record_type is HistoryRecordType.SCRIPT
            else catalog.get_research_record(record_id)
        )
        if self.record is None:
            raise CatalogError("The selected history record no longer exists.")
        self.revisions = self.chronicle.list_revisions(self.record_type, record_id)
        self.checkpoints = self.chronicle.list_checkpoints(self.record_type, record_id)
        self._worker: _IntegrityWorker | None = None
        self._integrity_cancel: Event | None = None
        self.setWindowTitle(f"CHRONICLE — {self._record_title()}")
        self.setMinimumSize(1180, 720)
        self.resize(1500, 900)
        self._build_ui()
        self._populate_revisions()
        self._select_initial_revision()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        heading = QLabel("CHRONICLE — History and comparison")
        heading.setObjectName("pageHeading")
        root.addWidget(heading)
        self.workspace = QSplitter(Qt.Orientation.Horizontal)
        self.workspace.setChildrenCollapsible(False)
        self.revision_panel = self._build_revision_panel()
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Historical content views")
        self._build_tabs()
        self.inspector = self._build_inspector()
        self.workspace.addWidget(self.revision_panel)
        self.workspace.addWidget(self.tabs)
        self.workspace.addWidget(self.inspector)
        self.workspace.setStretchFactor(0, 0)
        self.workspace.setStretchFactor(1, 1)
        self.workspace.setStretchFactor(2, 0)
        saved = self.settings.get("chronicle.splitter_sizes", [280, 820, 320])
        if not isinstance(saved, list) or len(saved) != 3:
            saved = [280, 820, 320]
        self.workspace.setSizes([int(size) for size in saved])
        self.workspace.splitterMoved.connect(
            lambda: self.settings.set("chronicle.splitter_sizes", self.workspace.sizes())
        )
        root.addWidget(self.workspace, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        root.addWidget(buttons)

    def _build_revision_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.addWidget(QLabel("Revision navigator"))
        self.revision_order = QComboBox()
        self.revision_order.addItem("Newest first", True)
        self.revision_order.addItem("Oldest first", False)
        self.revision_order.setCurrentIndex(
            0 if self.settings.get("chronicle.revision_descending", True) else 1
        )
        self.revision_order.currentIndexChanged.connect(self._revision_order_changed)
        layout.addWidget(self.revision_order)
        self.revision_filter = QCheckBox("Bookmarked only")
        layout.addWidget(self.revision_filter)
        self.revision_filter.toggled.connect(self._populate_revisions)
        self.revision_table = QTableWidget(0, 6)
        self.revision_table.setHorizontalHeaderLabels(
            ["Revision", "Title / summary", "Created", "Reason", "Checkpoint", "Bookmark"]
        )
        self.revision_table.setAccessibleName("Revision history navigator")
        self.revision_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.revision_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.revision_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.revision_table.horizontalHeader().setStretchLastSection(True)
        self.revision_table.itemSelectionChanged.connect(self._revision_selected)
        layout.addWidget(self.revision_table, 1)
        self.first_revision = QComboBox()
        self.second_revision = QComboBox()
        self.first_revision.setAccessibleName("Earlier comparison revision")
        self.second_revision.setAccessibleName("Later comparison revision")
        for combo in (self.first_revision, self.second_revision):
            combo.currentIndexChanged.connect(self._compare_selections)
        form = QFormLayout()
        form.addRow("Earlier", self.first_revision)
        form.addRow("Later", self.second_revision)
        layout.addLayout(form)
        compare_toolbar = QHBoxLayout()
        for label, callback in (
            ("Compare", self._compare_selections),
            ("Previous", self._compare_previous),
            ("Current", self._compare_current),
            ("First", self._compare_first),
            ("Reverse", self._reverse_comparison),
            ("Clear", self._clear_comparison),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            compare_toolbar.addWidget(button)
        layout.addLayout(compare_toolbar)
        self.checkpoint_filter = QComboBox()
        self.checkpoint_filter.addItem("Compare checkpoint…", None)
        for checkpoint in self.checkpoints:
            number = next(
                (
                    revision.revision_number
                    for revision in self.revisions
                    if revision.id
                    == (checkpoint.script_revision_id or checkpoint.research_revision_id)
                ),
                None,
            )
            if number is not None:
                self.checkpoint_filter.addItem(checkpoint.name, number)
        self.checkpoint_filter.currentIndexChanged.connect(self._compare_checkpoint)
        layout.addWidget(self.checkpoint_filter)
        action_row = QHBoxLayout()
        for label, callback in (
            ("Open snapshot", self._open_snapshot),
            ("Rename revision", self._rename_revision),
            ("Checkpoint", self._create_checkpoint),
            ("Manage checkpoint", self._manage_checkpoint),
            ("Delete checkpoint", self._delete_checkpoint),
            ("Bookmark", self._toggle_bookmark),
            ("Restore", self._restore),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            if label == "Restore" and not self.allow_restore:
                button.setEnabled(False)
                button.setToolTip("Save or discard open editor changes before restoring.")
            action_row.addWidget(button)
        layout.addLayout(action_row)
        retention = QPushButton("Preview revision retention")
        retention.clicked.connect(self._preview_retention)
        layout.addWidget(retention)
        return panel

    def _preview_retention(self) -> None:
        keep, accepted = QInputDialog.getInt(
            self,
            "Revision retention preview",
            "Latest revisions to keep (0 means keep all):",
            int(self.settings.get("chronicle.retention_keep_latest", 0)),
            0,
        )
        if not accepted:
            return
        try:
            preview = self.chronicle.preview_retention(self.record_type, self.record_id, keep)
        except (SQLAlchemyError, ValueError) as error:
            QMessageBox.warning(self, "Retention preview unavailable", str(error))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Revision retention preview")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Preview only. No revisions or references will be changed."))
        results = QPlainTextEdit(
            f"Snapshot payload: {preview.snapshot_bytes:,} UTF-8 bytes\n"
            f"Candidate payload: {preview.candidate_bytes:,} UTF-8 bytes\n\n"
            f"Kept ({len(preview.kept)}): "
            + (", ".join(f"r{number}" for number in preview.kept) or "None")
            + f"\n\nOlder, unprotected candidates ({len(preview.candidates)}): "
            + (", ".join(f"r{number}" for number in preview.candidates) or "None")
        )
        results.setReadOnly(True)
        results.setAccessibleName("Revision retention preview results")
        layout.addWidget(results)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def _build_tabs(self) -> None:
        self.overview = QPlainTextEdit()
        self.overview.setReadOnly(True)
        self.overview.setAccessibleName("Chronicle history overview")
        self.tabs.addTab(self.overview, "Overview")
        self.snapshot = QPlainTextEdit()
        self.snapshot.setReadOnly(True)
        self.snapshot.setAccessibleName("Read-only historical snapshot")
        self.snapshot.setFont(code_font(int(self.settings.get("chronicle.font_size", 13))))
        self.tabs.addTab(self.snapshot, "Snapshot")
        self.comparison = ComparisonPanel(self.settings, self.theme_provider)
        self.tabs.addTab(self.comparison, "Compare")
        self.metadata_table = QTableWidget(0, 4)
        self.metadata_table.setHorizontalHeaderLabels(
            ["Field", "Earlier value", "Later value", "Change"]
        )
        self.metadata_table.setAccessibleName("Historical metadata comparison")
        self.metadata_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.metadata_table.horizontalHeader().setStretchLastSection(True)
        self.tabs.addTab(self.metadata_table, "Metadata")
        self.timeline_table = QTableWidget(0, 3)
        self.timeline_table.setHorizontalHeaderLabels(["Timestamp", "Event", "Description"])
        self.timeline_table.setAccessibleName("Record revision timeline")
        self.timeline_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.timeline_table.horizontalHeader().setStretchLastSection(True)
        self.timeline_table.cellDoubleClicked.connect(self._open_timeline_revision)
        timeline_filters = QHBoxLayout()
        self.timeline_event_filter = QComboBox()
        self.timeline_event_filter.addItem("All event types", None)
        for event_type in (
            "record-created",
            "research-record-created",
            "record-duplicated",
            "record-archived",
            "record-unarchived",
            "record-deleted",
            "record-restored",
            "record-permanently-deleted",
            "record-tags-changed",
            "category-changed",
            "classification-changed",
            "review-status-changed",
            "draft-autosaved",
            "draft-recovered",
            "draft-discarded",
            "revision-created",
            "revision-title-updated",
            "checkpoint-created",
            "checkpoint-modified",
            "checkpoint-deleted",
            "bookmark-created",
            "bookmark-modified",
            "bookmark-removed",
            "annotation-created",
            "annotation-modified",
            "annotation-deleted",
            "revision-restored",
            "research-revision-restored",
            "record-modified",
        ):
            self.timeline_event_filter.addItem(event_type.replace("-", " ").title(), event_type)
        self.timeline_start = QLineEdit()
        self.timeline_start.setPlaceholderText("Start date YYYY-MM-DD")
        self.timeline_start.setAccessibleName("Timeline start date")
        self.timeline_end = QLineEdit()
        self.timeline_end.setPlaceholderText("End date YYYY-MM-DD")
        self.timeline_end.setAccessibleName("Timeline end date")
        self.timeline_apply = QPushButton("Apply timeline filters")
        self.timeline_apply.clicked.connect(self._populate_timeline)
        timeline_filters.addWidget(self.timeline_event_filter)
        timeline_filters.addWidget(self.timeline_start)
        timeline_filters.addWidget(self.timeline_end)
        timeline_filters.addWidget(self.timeline_apply)
        timeline_page = QWidget()
        timeline_layout = QVBoxLayout(timeline_page)
        timeline_layout.addLayout(timeline_filters)
        timeline_layout.addWidget(self.timeline_table, 1)
        self.tabs.addTab(timeline_page, "Timeline")
        integrity = QWidget()
        integrity_layout = QVBoxLayout(integrity)
        self.integrity_status = QLabel("Integrity verification has not been run.")
        self.integrity_status.setWordWrap(True)
        integrity_layout.addWidget(self.integrity_status)
        self.integrity_run = QPushButton("Run read-only integrity check")
        self.integrity_run.clicked.connect(self._run_integrity_check)
        integrity_layout.addWidget(self.integrity_run)
        self.integrity_cancel = QPushButton("Cancel integrity check")
        self.integrity_cancel.setEnabled(False)
        self.integrity_cancel.clicked.connect(self._cancel_integrity_check)
        integrity_layout.addWidget(self.integrity_cancel)
        self.integrity_export = QPushButton("Export sanitized integrity report")
        self.integrity_export.setEnabled(False)
        self.integrity_export.clicked.connect(self._export_integrity_report)
        integrity_layout.addWidget(self.integrity_export)
        self.integrity_copy = QPushButton("Copy diagnostic summary")
        self.integrity_copy.setEnabled(False)
        self.integrity_copy.clicked.connect(self._copy_integrity_summary)
        integrity_layout.addWidget(self.integrity_copy)
        self.integrity_open = QPushButton("Open affected record history")
        self.integrity_open.setEnabled(False)
        self.integrity_open.clicked.connect(self._open_integrity_record)
        integrity_layout.addWidget(self.integrity_open)
        self._integrity_report: IntegrityReport | None = None
        self.integrity_findings = QTableWidget(0, 4)
        self.integrity_findings.setHorizontalHeaderLabels(
            ["Status", "Finding", "Record", "Revision"]
        )
        self.integrity_findings.setAccessibleName("Repository integrity findings")
        self.integrity_findings.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.integrity_findings.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.integrity_findings.currentCellChanged.connect(self._integrity_finding_selected)
        self.integrity_findings.horizontalHeader().setStretchLastSection(True)
        integrity_layout.addWidget(self.integrity_findings, 1)
        self.tabs.addTab(integrity, "Integrity")

    def _build_inspector(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.addWidget(QLabel("Revision inspector"))
        self.inspector_text = QPlainTextEdit()
        self.inspector_text.setReadOnly(True)
        self.inspector_text.setAccessibleName("Selected revision details")
        layout.addWidget(self.inspector_text, 1)
        self.annotation_search = QLineEdit()
        self.annotation_search.setPlaceholderText("Search annotations")
        self.annotation_search.setAccessibleName("Search revision annotations")
        self.annotation_search.textChanged.connect(self._annotation_search_changed)
        layout.addWidget(self.annotation_search)
        annotation_actions = QHBoxLayout()
        for label, callback in (
            ("Add annotation", self._add_annotation),
            ("Edit", self._edit_annotation),
            ("Delete", self._delete_annotation),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            annotation_actions.addWidget(button)
        layout.addLayout(annotation_actions)
        self.annotation_list = QTableWidget(0, 2)
        self.annotation_list.setHorizontalHeaderLabels(["Annotation", "Modified"])
        self.annotation_list.setAccessibleName("Revision annotations")
        self.annotation_list.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.annotation_list.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.annotation_list, 1)
        return panel

    def _populate_revisions(self, *_args) -> None:
        descending = bool(self.revision_order.currentData())
        self.settings.set("chronicle.revision_descending", descending)
        self.revisions = self.chronicle.list_revisions(
            self.record_type, self.record_id, descending=descending
        )
        bookmarks = self.chronicle.bookmarked_revision_ids(self.record_type, self.record_id)
        if self.revision_filter.isChecked():
            self.revisions = [item for item in self.revisions if item.id in bookmarks]
        titles = self.chronicle.revision_titles(
            self.record_type, [revision.id for revision in self.revisions]
        )
        self.checkpoints = self.chronicle.list_checkpoints(self.record_type, self.record_id)
        checkpoint_revision_ids = {
            item.script_revision_id or item.research_revision_id for item in self.checkpoints
        }
        self.revision_table.setRowCount(len(self.revisions))
        current = getattr(self.record, "current_revision", -1)
        for row, revision in enumerate(self.revisions):
            title = titles.get(revision.id, revision.change_summary)
            values = (
                f"r{revision.revision_number}"
                f"{' • current' if revision.revision_number == current else ''}",
                title,
                revision.created_at.isoformat(),
                revision.creation_reason,
                "◆" if revision.id in checkpoint_revision_ids else "",
                "★" if revision.id in bookmarks else "",
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(REVISION_ID_ROLE, revision.id)
                if column == 4:
                    item.setData(
                        Qt.ItemDataRole.AccessibleTextRole,
                        f"Checkpoint indicator: {'yes' if value else 'no'}",
                    )
                if column == 5:
                    item.setData(
                        Qt.ItemDataRole.AccessibleTextRole,
                        f"Bookmark indicator: {'yes' if value else 'no'}",
                    )
                self.revision_table.setItem(row, column, item)
        self.revision_table.resizeColumnsToContents()
        self._populate_revision_selectors()
        self.checkpoint_filter.blockSignals(True)
        selected_checkpoint = self.checkpoint_filter.currentData()
        self.checkpoint_filter.clear()
        self.checkpoint_filter.addItem("Compare checkpoint…", None)
        for checkpoint in self.checkpoints:
            revision_number = next(
                (
                    revision.revision_number
                    for revision in self.revisions
                    if revision.id
                    == (checkpoint.script_revision_id or checkpoint.research_revision_id)
                ),
                None,
            )
            if revision_number is not None:
                self.checkpoint_filter.addItem(checkpoint.name, revision_number)
        if selected_checkpoint is not None:
            index = self.checkpoint_filter.findData(selected_checkpoint)
            if index >= 0:
                self.checkpoint_filter.setCurrentIndex(index)
        self.checkpoint_filter.blockSignals(False)
        self._update_overview()
        self._populate_timeline()

    def _populate_revision_selectors(self) -> None:
        revisions = sorted(self.revisions, key=lambda item: item.revision_number)
        for combo in (self.first_revision, self.second_revision):
            current_value = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for revision in revisions:
                combo.addItem(
                    f"r{revision.revision_number} — {revision.change_summary}",
                    revision.revision_number,
                )
            index = combo.findData(current_value)
            combo.setCurrentIndex(index if index >= 0 else max(0, combo.count() - 1))
            combo.blockSignals(False)
        if len(revisions) > 1:
            self.first_revision.setCurrentIndex(0)
            self.second_revision.setCurrentIndex(len(revisions) - 1)

    def _select_initial_revision(self) -> None:
        if self.revision_table.rowCount():
            self.revision_table.selectRow(0)
        if self.first_revision.count() and self.second_revision.count():
            self._compare_selections()

    def _revision_selected(self) -> None:
        selected = self._selected_revision()
        if selected is None:
            return
        self._show_revision(selected)

    def _show_revision(self, revision: ScriptRevisionRecord | ResearchRevisionRecord) -> None:
        snapshot = self.chronicle.get_snapshot(
            self.record_type, self.record_id, revision.revision_number
        )
        if self.record_type is HistoryRecordType.SCRIPT:
            content = str(snapshot["source_text"])
        else:
            content = json.dumps(snapshot["metadata"], ensure_ascii=False, indent=2, sort_keys=True)
        self.snapshot.setPlainText(content)
        metadata = self._revision_metadata(revision)
        self.inspector_text.setPlainText(
            "\n".join(
                (
                    f"Revision: {revision.revision_number}",
                    f"ID: {revision.id}",
                    f"Parent record: {self.record_id}",
                    f"Previous revision: {revision.previous_revision_id or 'None'}",
                    f"Created: {revision.created_at.isoformat()}",
                    f"Author: {revision.author_label or 'Not recorded'}",
                    f"Reason: {revision.creation_reason}",
                    f"Summary: {revision.change_summary}",
                    "Content checksum: "
                    f"{getattr(revision, 'content_checksum', 'Documentation-only')}",
                    f"Metadata checksum: {revision.metadata_checksum or 'Legacy / unavailable'}",
                    f"Restored from: {revision.restoration_source_id or 'Not applicable'}",
                    f"Metadata fields: {len(metadata)}",
                )
            )
        )
        self._populate_annotations(revision.id)
        self._populate_metadata()
        self._update_overview(revision)

    def _populate_annotations(self, revision_id: str) -> None:
        self._annotation_revision_id = revision_id
        annotations = self.chronicle.list_annotations(
            self.record_type, revision_id, query=self.annotation_search.text()
        )
        self.annotation_list.setRowCount(len(annotations))
        for row, annotation in enumerate(annotations):
            title = QTableWidgetItem(annotation.title)
            title.setData(REVISION_ID_ROLE, annotation.id)
            self.annotation_list.setItem(row, 0, title)
            self.annotation_list.setItem(
                row, 1, QTableWidgetItem(annotation.modified_at.isoformat())
            )

    def _annotation_search_changed(self, _query: str) -> None:
        revision_id = getattr(self, "_annotation_revision_id", None)
        if revision_id is not None:
            self._populate_annotations(revision_id)

    def _populate_metadata(self) -> None:
        before_number = self.first_revision.currentData()
        after_number = self.second_revision.currentData()
        if before_number is None or after_number is None:
            self.metadata_table.setRowCount(0)
            return
        before = self.chronicle.get_snapshot(self.record_type, self.record_id, before_number)
        after = self.chronicle.get_snapshot(self.record_type, self.record_id, after_number)
        before_meta = dict(before["metadata"])
        after_meta = dict(after["metadata"])
        changes = compare_metadata(before_meta, after_meta)
        self.metadata_table.setRowCount(len(changes))
        for row, change in enumerate(changes):
            values = (
                change.field,
                json.dumps(change.before, ensure_ascii=False, sort_keys=True),
                json.dumps(change.after, ensure_ascii=False, sort_keys=True),
                change.change_type,
            )
            for column, value in enumerate(values):
                self.metadata_table.setItem(row, column, QTableWidgetItem(value))

    def _compare_selections(self, *_args) -> None:
        before_number = self.first_revision.currentData()
        after_number = self.second_revision.currentData()
        self._populate_metadata()
        if before_number is None or after_number is None or before_number == after_number:
            self.comparison.clear_comparison()
            return
        before = self.chronicle.get_snapshot(self.record_type, self.record_id, before_number)
        after = self.chronicle.get_snapshot(self.record_type, self.record_id, after_number)
        if self.record_type is HistoryRecordType.SCRIPT:
            before_text = str(before["source_text"])
            after_text = str(after["source_text"])
        else:
            before_text = json.dumps(
                before["metadata"], ensure_ascii=False, indent=2, sort_keys=True
            )
            after_text = json.dumps(after["metadata"], ensure_ascii=False, indent=2, sort_keys=True)
        self.comparison.compare(
            before_text,
            after_text,
            before_label=f"r{before_number}",
            after_label=f"r{after_number}",
        )

    def _compare_previous(self) -> None:
        current = self.second_revision.currentData()
        numbers = sorted(revision.revision_number for revision in self.revisions)
        if current not in numbers or len(numbers) < 2:
            return
        index = numbers.index(current)
        previous = numbers[max(0, index - 1)]
        self._set_comparison(previous, current)

    def _compare_current(self) -> None:
        current = getattr(self.record, "current_revision", None)
        numbers = sorted(revision.revision_number for revision in self.revisions)
        if current is None or not numbers:
            return
        previous = numbers[-2] if len(numbers) > 1 else numbers[-1]
        self._set_comparison(previous, current)

    def _compare_first(self) -> None:
        numbers = sorted(revision.revision_number for revision in self.revisions)
        if numbers:
            self._set_comparison(numbers[0], numbers[-1])

    def _set_comparison(self, before: int, after: int) -> None:
        self.first_revision.setCurrentIndex(self.first_revision.findData(before))
        self.second_revision.setCurrentIndex(self.second_revision.findData(after))
        self.tabs.setCurrentWidget(self.comparison)
        self._compare_selections()

    def _reverse_comparison(self) -> None:
        first = self.first_revision.currentData()
        second = self.second_revision.currentData()
        if first is None or second is None:
            return
        self._set_comparison(second, first)

    def _compare_checkpoint(self, index: int) -> None:
        checkpoint_revision = self.checkpoint_filter.itemData(index)
        if checkpoint_revision is None:
            return
        current = getattr(self.record, "current_revision", None)
        if current is not None:
            self._set_comparison(int(checkpoint_revision), int(current))

    def _clear_comparison(self) -> None:
        self.comparison.clear_comparison()
        self.metadata_table.setRowCount(0)

    def _open_snapshot(self) -> None:
        selected = self._selected_revision()
        if selected is None:
            return
        self._show_revision(selected)
        self.tabs.setCurrentWidget(self.snapshot)

    def _create_checkpoint(self) -> None:
        revision = self._selected_revision()
        if revision is None:
            return
        name, accepted = QInputDialog.getText(self, "Create checkpoint", "Checkpoint name:")
        if not accepted:
            return
        description, accepted = QInputDialog.getMultiLineText(
            self, "Checkpoint description", "Optional description:"
        )
        if not accepted:
            return
        try:
            self.chronicle.create_checkpoint(
                self.record_type,
                self.record_id,
                revision.revision_number,
                name,
                description=description,
            )
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Checkpoint not created", str(error))
            return
        self._populate_revisions()

    def _rename_revision(self) -> None:
        revision = self._selected_revision()
        if revision is None:
            return
        current_title = self.chronicle.revision_title(self.record_type, revision.id)
        title, accepted = QInputDialog.getText(
            self,
            "Rename revision",
            "Revision title:",
            text=current_title or revision.change_summary,
        )
        if not accepted:
            return
        try:
            self.chronicle.set_revision_title(self.record_type, self.record_id, revision.id, title)
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Revision title not updated", str(error))
            return
        self._populate_revisions()

    def _manage_checkpoint(self) -> None:
        if not self.checkpoints:
            QMessageBox.information(self, "Manage checkpoint", "This record has no checkpoints.")
            return
        names = [item.name for item in self.checkpoints]
        name, accepted = QInputDialog.getItem(
            self, "Rename checkpoint", "Checkpoint:", names, 0, False
        )
        if not accepted:
            return
        checkpoint = next(item for item in self.checkpoints if item.name == name)
        updated_name, accepted = QInputDialog.getText(
            self, "Rename checkpoint", "New name:", text=checkpoint.name
        )
        if not accepted:
            return
        description, accepted = QInputDialog.getMultiLineText(
            self,
            "Edit checkpoint description",
            "Description:",
            checkpoint.description,
        )
        if not accepted:
            return
        annotation, accepted = QInputDialog.getMultiLineText(
            self, "Edit checkpoint annotation", "Annotation:", checkpoint.annotation
        )
        if not accepted:
            return
        try:
            self.chronicle.update_checkpoint(
                checkpoint.id,
                name=updated_name,
                description=description,
                annotation=annotation,
            )
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Checkpoint not updated", str(error))
            return
        self._populate_revisions()

    def _delete_checkpoint(self) -> None:
        if not self.checkpoints:
            QMessageBox.information(self, "Delete checkpoint", "This record has no checkpoints.")
            return
        names = [item.name for item in self.checkpoints]
        name, accepted = QInputDialog.getItem(
            self, "Delete checkpoint", "Checkpoint:", names, 0, False
        )
        if not accepted:
            return
        checkpoint = next(item for item in self.checkpoints if item.name == name)
        if (
            QMessageBox.question(
                self,
                "Delete checkpoint",
                f"Delete checkpoint “{checkpoint.name}”? Its revision will remain.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.chronicle.delete_checkpoint(checkpoint.id)
        self._populate_revisions()

    def _toggle_bookmark(self) -> None:
        revision = self._selected_revision()
        if revision is None:
            return
        bookmarked = revision.id in self.chronicle.bookmarked_revision_ids(
            self.record_type, self.record_id
        )
        if bookmarked:
            choice = QMessageBox.question(
                self,
                "Bookmarked revision",
                "Edit the bookmark note? Choose No to remove the bookmark.",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Yes,
            )
            if choice == QMessageBox.StandardButton.Cancel:
                return
            if choice == QMessageBox.StandardButton.No:
                self.chronicle.remove_bookmark(self.record_type, revision.id)
            else:
                note, accepted = QInputDialog.getText(
                    self,
                    "Edit bookmark note",
                    "Note:",
                    text=self.chronicle.bookmark_note(self.record_type, revision.id) or "",
                )
                if not accepted:
                    return
                self.chronicle.add_bookmark(
                    self.record_type, self.record_id, revision.id, note=note
                )
        else:
            note, accepted = QInputDialog.getText(
                self, "Bookmark revision", "Optional bookmark note:"
            )
            if not accepted:
                return
            self.chronicle.add_bookmark(self.record_type, self.record_id, revision.id, note=note)
        self._populate_revisions()

    def _add_annotation(self) -> None:
        revision = self._selected_revision()
        if revision is None:
            return
        title, accepted = QInputDialog.getText(self, "Add annotation", "Title:")
        if not accepted:
            return
        body, accepted = QInputDialog.getMultiLineText(
            self, "Add annotation", "Plain-text annotation:"
        )
        if not accepted:
            return
        try:
            self.chronicle.create_annotation(
                self.record_type,
                self.record_id,
                revision.id,
                title=title,
                body=body,
            )
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Annotation not created", str(error))
            return
        self._populate_annotations(revision.id)

    def _edit_annotation(self) -> None:
        selected = self.annotation_list.selectedItems()
        if not selected:
            return
        annotation_id = str(selected[0].data(REVISION_ID_ROLE))
        annotation = self._annotation_by_id(annotation_id)
        if annotation is None:
            return
        title, accepted = QInputDialog.getText(
            self, "Edit annotation title", "Title:", text=annotation.title
        )
        if not accepted:
            return
        body, accepted = QInputDialog.getMultiLineText(
            self, "Edit annotation", "Plain-text annotation:", annotation.body
        )
        if not accepted:
            return
        try:
            self.chronicle.update_annotation(
                annotation.id,
                title=title,
                body=body,
                author_label=annotation.author_label,
            )
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Annotation not updated", str(error))
            return
        self._populate_annotations(
            annotation.script_revision_id or annotation.research_revision_id or ""
        )

    def _delete_annotation(self) -> None:
        selected = self.annotation_list.selectedItems()
        if not selected:
            return
        annotation_id = str(selected[0].data(REVISION_ID_ROLE))
        annotation = self._annotation_by_id(annotation_id)
        if annotation is None:
            return
        if (
            QMessageBox.question(
                self,
                "Delete annotation",
                f"Delete annotation “{annotation.title}”? Historical snapshots are unchanged.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.chronicle.delete_annotation(annotation.id)
        self._populate_annotations(
            annotation.script_revision_id or annotation.research_revision_id or ""
        )

    def _annotation_by_id(self, identifier: str) -> RevisionAnnotationRecord | None:
        with self.database.session_scope() as session:
            return session.scalar(
                select(RevisionAnnotationRecord).where(RevisionAnnotationRecord.id == identifier)
            )

    def _restore(self) -> None:
        if not self.allow_restore:
            return
        revision = self._selected_revision()
        if revision is None:
            return
        current = getattr(self.record, "current_revision", None)
        if revision.revision_number == current:
            QMessageBox.information(
                self,
                "Revision already current",
                "The selected revision is already current; no new revision was created.",
            )
            return
        if self.record_type is HistoryRecordType.SCRIPT:
            assert isinstance(self.record, ScriptRecord)
            message = (
                f"Restore r{revision.revision_number} as a new revision? "
                f"The current classification ({self.record.risk_level}) and review status "
                f"({self.record.review_status}) will be preserved."
            )
        else:
            assert isinstance(self.record, ResearchRecord)
            message = (
                f"Restore documentation r{revision.revision_number} as a new revision? "
                f"The current classification ({self.record.risk_level}) and review status "
                f"({self.record.review_status}) will be preserved. "
                "No executable source is involved."
            )
        confirmation = QMessageBox(self)
        confirmation.setIcon(QMessageBox.Icon.Question)
        confirmation.setWindowTitle("Restore historical revision")
        confirmation.setText(message)
        confirmation.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        restore_metadata = QCheckBox(
            "Also restore metadata; current classification and review status stay unchanged."
        )
        if self.record_type is HistoryRecordType.SCRIPT:
            confirmation.setCheckBox(restore_metadata)
        if confirmation.exec() != QMessageBox.StandardButton.Yes:
            return
        try:
            if self.record_type is HistoryRecordType.SCRIPT:
                restored = self.catalog.restore_revision(
                    self.record_id,
                    revision.revision_number,
                    restore_metadata=restore_metadata.isChecked(),
                )
            else:
                restored = self.chronicle.restore_research_revision(
                    self.record_id, revision.revision_number
                )
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Restore failed", str(error))
            return
        if restored.current_revision == current:
            QMessageBox.information(
                self, "No changes to restore", "The selected content already matches the record."
            )
            return
        QMessageBox.information(
            self,
            "Revision restored",
            f"r{revision.revision_number} was restored from current r{current} as a new revision.",
        )
        self.accept()

    def _run_integrity_check(self) -> None:
        self.integrity_run.setEnabled(False)
        self.integrity_cancel.setEnabled(True)
        self.integrity_export.setEnabled(False)
        self.integrity_copy.setEnabled(False)
        self.integrity_open.setEnabled(False)
        self.integrity_status.setText("Checking database, history, references, and search indexes…")
        self.integrity_findings.setRowCount(0)
        self._integrity_report = None
        cancel_event = Event()
        self._integrity_cancel = cancel_event
        worker = _IntegrityWorker(IntegrityService(self.database), cancel_event)
        self._worker = worker
        worker.signals.completed.connect(self._integrity_completed)
        worker.signals.failed.connect(self._integrity_failed)
        QThreadPool.globalInstance().start(worker)

    def _cancel_integrity_check(self) -> None:
        if self._integrity_cancel is not None:
            self._integrity_cancel.set()
            self.integrity_cancel.setEnabled(False)
            self.integrity_status.setText("Cancelling after the current check…")

    def done(self, result: int) -> None:
        if self._worker is not None:
            self._cancel_integrity_check()
            return
        super().done(result)

    def _populate_timeline(self) -> None:
        start = None
        end = None
        try:
            if self.timeline_start.text().strip():
                from datetime import date

                start = date.fromisoformat(self.timeline_start.text().strip())
            if self.timeline_end.text().strip():
                from datetime import date

                end = date.fromisoformat(self.timeline_end.text().strip())
            event_type = self.timeline_event_filter.currentData()
            entries = self.chronicle.timeline(
                self.record_type,
                self.record_id,
                event_types={event_type} if event_type else None,
                start=start,
                end=end,
            )
        except ValueError as error:
            QMessageBox.warning(self, "Timeline filter invalid", str(error))
            return
        self.timeline_table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            values = (
                entry.created_at.isoformat(),
                entry.event_type,
                entry.summary,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(REVISION_ID_ROLE, entry.revision_id)
                self.timeline_table.setItem(row, column, item)

    def _open_timeline_revision(self, row: int, _column: int) -> None:
        revision_id = self.timeline_table.item(row, 1).data(REVISION_ID_ROLE)
        if not revision_id:
            return
        revision_row = next(
            (index for index, revision in enumerate(self.revisions) if revision.id == revision_id),
            -1,
        )
        if revision_row >= 0:
            self.revision_table.selectRow(revision_row)
            self._open_snapshot()

    @Slot(object)
    def _integrity_completed(self, report: IntegrityReport) -> None:
        self._worker = None
        self._integrity_cancel = None
        self._integrity_report = report
        self.integrity_run.setEnabled(True)
        self.integrity_cancel.setEnabled(False)
        self.integrity_export.setEnabled(True)
        self.integrity_copy.setEnabled(True)
        total_revisions = report.counts["script_revisions"] + report.counts["research_revisions"]
        self.integrity_status.setText(
            f"{'Cancelled' if report.cancelled else 'Status: ' + report.status.value}"
            f" · {len(report.findings)} check result(s) · {report.duration_ms:.1f} ms"
            f" · {report.started_at.isoformat()}\n"
            f"total revisions: {total_revisions} · "
            + " · ".join(
                f"{key.replace('_', ' ')}: {value}" for key, value in report.counts.items()
            )
        )
        self.integrity_findings.setRowCount(len(report.findings))
        for row, finding in enumerate(report.findings):
            values = (
                finding.status.value,
                f"{finding.code}: {finding.message}",
                finding.record_type or "",
                str(finding.revision_number or ""),
            )
            for column, value in enumerate(values):
                self.integrity_findings.setItem(row, column, QTableWidgetItem(value))

    @Slot(str)
    def _integrity_failed(self, message: str) -> None:
        self._worker = None
        self._integrity_cancel = None
        self.integrity_run.setEnabled(True)
        self.integrity_cancel.setEnabled(False)
        self.integrity_status.setText("Integrity check failed. Run the check again to retry.")
        QMessageBox.warning(self, "Integrity check failed", message)

    def _export_integrity_report(self) -> None:
        report = self._integrity_report
        if report is None:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export sanitized integrity report", "scarab-integrity.json", "JSON (*.json)"
        )
        if filename:
            try:
                Path(filename).write_text(IntegrityService.sanitized_json(report), encoding="utf-8")
            except OSError as error:
                QMessageBox.warning(self, "Integrity report export failed", str(error))

    def _copy_integrity_summary(self) -> None:
        if self._integrity_report is not None:
            QApplication.clipboard().setText(
                IntegrityService.sanitized_json(self._integrity_report)
            )

    def _integrity_finding_selected(self, row: int, *_: int) -> None:
        report = self._integrity_report
        self.integrity_open.setEnabled(
            report is not None
            and 0 <= row < len(report.findings)
            and report.findings[row].record_id is not None
            and report.findings[row].record_type
            in (HistoryRecordType.SCRIPT, HistoryRecordType.RESEARCH)
        )

    def _open_integrity_record(self) -> None:
        row = self.integrity_findings.currentRow()
        report = self._integrity_report
        if report is None or not 0 <= row < len(report.findings):
            return
        finding = report.findings[row]
        if finding.record_id is None or finding.record_type is None:
            return
        try:
            dialog = (
                self
                if finding.record_id == self.record_id and finding.record_type == self.record_type
                else ChronicleDialog(
                    self.database,
                    self.catalog,
                    finding.record_type,
                    finding.record_id,
                    self.settings,
                    self.theme_provider,
                    self,
                    allow_restore=False,
                )
            )
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Affected record unavailable", str(error))
            return
        if finding.revision_number is not None:
            dialog.revision_filter.setChecked(False)
            for index, revision in enumerate(dialog.revisions):
                if revision.revision_number == finding.revision_number:
                    dialog.revision_table.selectRow(index)
                    dialog._open_snapshot()
                    break
        else:
            dialog.tabs.setCurrentWidget(dialog.overview)
        if dialog is not self:
            dialog.exec()

    def _update_overview(
        self, revision: ScriptRevisionRecord | ResearchRevisionRecord | None = None
    ) -> None:
        current_revision = getattr(self.record, "current_revision", 0)
        title = self._record_title()
        revisions = self.revisions
        details = [
            f"Record: {title}",
            f"Record type: {self.record_type.value}",
            f"Record identifier: {self.record_id}",
            f"Current revision: r{current_revision}",
            f"Stored revisions: {len(revisions)}",
            f"Checkpoints: {len(self.checkpoints)}",
        ]
        if revision is not None:
            details.extend(
                (
                    "",
                    f"Selected revision: r{revision.revision_number}",
                    f"Reason: {revision.creation_reason}",
                    f"Summary: {revision.change_summary}",
                )
            )
        self.overview.setPlainText("\n".join(details))

    def _selected_revision(self) -> ScriptRevisionRecord | ResearchRevisionRecord | None:
        row = self.revision_table.currentRow()
        if row < 0 or row >= len(self.revisions):
            return None
        return self.revisions[row]

    def _revision_order_changed(self, *_args) -> None:
        self._populate_revisions()

    def _record_title(self) -> str:
        if isinstance(self.record, ScriptRecord):
            return self.record.name
        return self.record.title

    @staticmethod
    def _revision_metadata(
        revision: ScriptRevisionRecord | ResearchRevisionRecord,
    ) -> dict[str, object]:
        return json.loads(revision.metadata_snapshot)

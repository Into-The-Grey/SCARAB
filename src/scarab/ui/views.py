"""Workspace pages."""

from collections.abc import Callable
from datetime import date
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from scarab import __version__
from scarab.constants import APP_DESCRIPTION
from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.models.classifications import CATEGORIES, RISK_CLASSIFICATIONS
from scarab.models.entities import AuditEvent, CategoryRecord
from scarab.services.audit import AuditFilters, AuditService
from scarab.ui.components import EmptyState, SectionHeading
from scarab.ui.hardware_workspace import HardwareSettings
from scarab.ui.library import ScriptLibraryPage
from scarab.ui.themes.spacing import spacing
from scarab.ui.themes.tokens import ThemeName
from scarab.ui.themes.typography import code_font

__all__ = ["ScriptLibraryPage"]


class Page(QWidget):
    def __init__(self, title: str, description: str) -> None:
        super().__init__()
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(*(spacing("spacing-06") for _ in range(4)))
        self.layout.setSpacing(spacing("spacing-05"))
        title_label = QLabel(title)
        title_label.setObjectName("pageHeading")
        self.layout.addWidget(title_label)
        description_label = QLabel(description)
        description_label.setObjectName("secondaryText")
        description_label.setWordWrap(True)
        self.layout.addWidget(description_label)


class OverviewPage(Page):
    def __init__(self, database: DatabaseManager) -> None:
        super().__init__("Overview", APP_DESCRIPTION)
        with database.session_scope() as session:
            category_count = len(session.scalars(select(CategoryRecord.identifier)).all())
            audit_count = len(session.scalars(select(AuditEvent.id)).all())
        self.layout.addWidget(SectionHeading("Workspace status"))
        status = QHBoxLayout()
        database_status = "Connected" if database.health_check() else "Unavailable"
        status.addWidget(self._fact("Database", database_status))
        status.addWidget(self._fact("Hardware", "Not connected"))
        status.addWidget(self._fact("Library", "No records"))
        status.addWidget(self._fact("Categories", str(category_count)))
        status.addWidget(self._fact("Risk classifications", str(len(RISK_CLASSIFICATIONS))))
        self.layout.addLayout(status)
        self.layout.addWidget(
            SectionHeading("Recently modified", "Records are shown here after they are added.")
        )
        self.layout.addWidget(
            EmptyState(
                "Your library is empty", "Add approved records in a future library milestone."
            )
        )
        self.layout.addWidget(QLabel(f"Total audit events: {audit_count}"))
        self.layout.addStretch(1)

    @staticmethod
    def _fact(label: str, value: str) -> QFrame:
        frame = QFrame()
        frame.setProperty("role", "panel")
        layout = QVBoxLayout(frame)
        layout.addWidget(QLabel(label))
        result = QLabel(value)
        result.setObjectName("factValue")
        layout.addWidget(result)
        return frame


class CategoriesPage(Page):
    def __init__(self) -> None:
        super().__init__(
            "Categories", "Organize records by platform, purpose, and research context."
        )
        self.table = QTableWidget(len(CATEGORIES), 3)
        self.table.setHorizontalHeaderLabels(["Category", "Description", "Handling"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAccessibleName("SCARAB category definitions")
        for row, category in enumerate(CATEGORIES):
            values = (
                category.name,
                category.description,
                "Restricted metadata only" if category.restricted else "Standard catalog",
            )
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
        self.table.resizeColumnsToContents()
        self.layout.addWidget(self.table, 1)


class AuditPage(Page):
    def __init__(self, database: DatabaseManager) -> None:
        super().__init__(
            "Audit Logs",
            "Search, filter, inspect, and export local audit events. "
            "Exports omit record content and IDs.",
        )
        self.service = AuditService(database)
        self.page_size = 100
        self.offset = 0
        self.events: list[AuditEvent] = []
        filters = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setAccessibleName("Search audit events")
        self.query.setPlaceholderText("Search events, actions, details, or identifiers")
        self.query.returnPressed.connect(self.apply_filters)
        filters.addWidget(self.query, 2)
        self.category = QComboBox()
        self.category.setAccessibleName("Filter audit events by category")
        self.category.addItem("All categories", None)
        for value in (
            "Repository",
            "Revision",
            "Checkpoint",
            "Bookmark",
            "Annotation",
            "Documentation",
            "Integrity",
            "Hardware",
            "Legacy",
        ):
            self.category.addItem(value, value)
        filters.addWidget(self.category)
        self.severity = QComboBox()
        self.severity.setAccessibleName("Filter audit events by severity")
        self.severity.addItem("All severities", None)
        for value in ("info", "warning", "error", "critical"):
            self.severity.addItem(value.title(), value)
        filters.addWidget(self.severity)
        self.result = QComboBox()
        self.result.setAccessibleName("Filter audit events by result")
        self.result.addItem("All results", None)
        for value in ("success", "failure", "cancelled"):
            self.result.addItem(value.title(), value)
        filters.addWidget(self.result)
        self.start_date = QLineEdit()
        self.start_date.setPlaceholderText("Start YYYY-MM-DD")
        self.start_date.setAccessibleName("Audit start date")
        filters.addWidget(self.start_date)
        self.end_date = QLineEdit()
        self.end_date.setPlaceholderText("End YYYY-MM-DD")
        self.end_date.setAccessibleName("Audit end date")
        filters.addWidget(self.end_date)
        apply_button = QPushButton("Apply")
        apply_button.clicked.connect(self.apply_filters)
        filters.addWidget(apply_button)
        clear_button = QPushButton("Clear")
        clear_button.clicked.connect(self.clear_filters)
        filters.addWidget(clear_button)
        self.layout.addLayout(filters)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["Time (UTC)", "Category", "Action", "Severity", "Result", "Record", "Revision"]
        )
        self.table.setAccessibleName("SCARAB audit log events")
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._show_details)
        self.layout.addWidget(self.table, 1)
        self.empty_state = EmptyState(
            "No matching audit events",
            "Change or clear the filters to see other local application events.",
        )
        self.layout.addWidget(self.empty_state)
        self.details = QPlainTextEdit()
        self.details.setAccessibleName("Selected audit event details")
        self.details.setReadOnly(True)
        self.details.setMaximumHeight(150)
        self.layout.addWidget(self.details)
        paging = QHBoxLayout()
        self.page_label = QLabel("No events")
        self.page_label.setAccessibleName("Audit pagination status")
        paging.addWidget(self.page_label)
        paging.addStretch(1)
        self.previous_page = QPushButton("Previous")
        self.previous_page.clicked.connect(self._previous_page)
        paging.addWidget(self.previous_page)
        self.next_page = QPushButton("Next")
        self.next_page.clicked.connect(self._next_page)
        paging.addWidget(self.next_page)
        export_button = QPushButton("Export current page (sanitized JSON)")
        export_button.clicked.connect(self._export_page)
        paging.addWidget(export_button)
        self.layout.addLayout(paging)
        for control in (self.category, self.severity, self.result):
            control.currentIndexChanged.connect(self.apply_filters)
        self.apply_filters()

    def _filters(self) -> AuditFilters:
        start_text = self.start_date.text().strip()
        end_text = self.end_date.text().strip()
        start = date.fromisoformat(start_text) if start_text else None
        end = date.fromisoformat(end_text) if end_text else None
        if start is not None and end is not None and start > end:
            raise ValueError("The audit start date must be on or before the end date.")
        return AuditFilters(
            query=self.query.text(),
            start=start,
            end=end,
            category=self.category.currentData(),
            severity=self.severity.currentData(),
            result=self.result.currentData(),
        )

    def apply_filters(self, *_args: object) -> None:
        try:
            filters = self._filters()
        except ValueError as error:
            QMessageBox.warning(self, "Audit filters invalid", str(error))
            return
        self.offset = 0
        self._load_page(filters)

    def clear_filters(self) -> None:
        self.query.clear()
        self.category.setCurrentIndex(0)
        self.severity.setCurrentIndex(0)
        self.result.setCurrentIndex(0)
        self.start_date.clear()
        self.end_date.clear()
        self.apply_filters()

    def _load_page(self, filters: AuditFilters | None = None) -> None:
        try:
            filters = filters or self._filters()
            total = self.service.count_events(filters)
            if self.offset >= total and total:
                self.offset = max(0, ((total - 1) // self.page_size) * self.page_size)
            self.events = self.service.list_events(
                filters, offset=self.offset, limit=self.page_size
            )
        except (SQLAlchemyError, ValueError) as error:
            QMessageBox.warning(self, "Audit events unavailable", str(error))
            return
        self.table.setRowCount(len(self.events))
        for row, event in enumerate(self.events):
            values = (
                event.created_at.isoformat(),
                event.event_category or "Legacy",
                event.action or event.event_type,
                event.severity or "unknown",
                event.result or "unknown",
                event.record_id or "",
                event.revision_id or "",
            )
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
        has_events = bool(self.events)
        self.table.setVisible(has_events)
        self.empty_state.setVisible(not has_events)
        self.details.clear()
        start = self.offset + 1 if total else 0
        end = self.offset + len(self.events)
        self.page_label.setText(f"Showing {start}–{end} of {total}")
        self.previous_page.setEnabled(self.offset > 0)
        self.next_page.setEnabled(self.offset + len(self.events) < total)

    def _previous_page(self) -> None:
        self.offset = max(0, self.offset - self.page_size)
        self._load_page()

    def _next_page(self) -> None:
        self.offset += self.page_size
        self._load_page()

    def _show_details(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self.events):
            event = self.events[row]
            self.details.setPlainText(event.details)

    def _export_page(self) -> None:
        if not self.events:
            QMessageBox.information(self, "Export audit events", "There are no events to export.")
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export sanitized audit events", "scarab-audit-events.json", "JSON (*.json)"
        )
        if not filename:
            return
        destination = Path(filename).with_suffix(".json")
        if (
            destination.exists()
            and QMessageBox.question(
                self, "Overwrite export", f'"{destination.name}" already exists. Replace it?'
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            destination.write_text(self.service.sanitized_json(self.events), encoding="utf-8")
        except OSError as error:
            QMessageBox.warning(self, "Audit export failed", str(error))


class SettingsPage(Page):
    def __init__(
        self,
        settings: SettingsRepository,
        database: DatabaseManager,
        on_theme_change: Callable[[ThemeName], None],
        on_scale_change: Callable[[int], None],
        on_density_change: Callable[[str], None],
        on_sidebar_change: Callable[[bool], None],
        on_inspector_change: Callable[[bool], None],
        on_editor_settings_change: Callable[[], None],
        on_hardware_settings_change: Callable[[], None],
    ) -> None:
        super().__init__(
            "Settings", "Application preferences are stored in the local SCARAB database."
        )
        self._settings = settings
        form = QFormLayout()
        self.theme = QComboBox()
        theme_names = {
            ThemeName.WHITE: "White",
            ThemeName.GRAY10: "Gray 10",
            ThemeName.GRAY90: "Gray 90",
            ThemeName.GRAY100: "Gray 100",
            ThemeName.SYSTEM: "System",
        }
        for key, label in theme_names.items():
            self.theme.addItem(label, key.value)
        saved_theme = str(settings.get("appearance.theme", ThemeName.GRAY100.value))
        self.theme.setCurrentIndex(max(0, self.theme.findData(saved_theme)))
        self.theme.currentIndexChanged.connect(
            lambda index: on_theme_change(ThemeName(self.theme.itemData(index)))
        )
        form.addRow("Theme", self.theme)

        self.scale = QComboBox()
        for scale in (100, 110, 125):
            self.scale.addItem(f"{scale}%", scale)
        saved_scale = settings.get("appearance.scale", 100)
        self.scale.setCurrentIndex(max(0, self.scale.findData(saved_scale)))
        self.scale.currentIndexChanged.connect(
            lambda index: on_scale_change(self.scale.itemData(index))
        )
        form.addRow("Interface scaling", self.scale)

        self.code_size = QSpinBox()
        self.code_size.setRange(10, 24)
        self.code_size.setSuffix(" pt")
        self.code_size.setAccessibleName("Code preview font size")
        self.code_size.setValue(int(settings.get("appearance.code_font_size", 14)))
        self.code_size.valueChanged.connect(self._update_code_preview)
        form.addRow("Code preview font size", self.code_size)
        self.code_preview = QPlainTextEdit(
            f"Preview text — IBM Plex Mono {self.code_size.value()} pt"
        )
        self.code_preview.setAccessibleName("IBM Plex Mono code preview")
        self.code_preview.setReadOnly(True)
        self.code_preview.setMaximumHeight(70)
        self.code_preview.setFont(code_font(self.code_size.value()))

        self.density = QComboBox()
        self.density.addItem("Compact", "compact")
        self.density.addItem("Comfortable", "comfortable")
        saved_density = settings.get("appearance.table_density", "comfortable")
        self.density.setCurrentIndex(max(0, self.density.findData(saved_density)))
        self.density.currentIndexChanged.connect(
            lambda index: on_density_change(self.density.itemData(index))
        )
        form.addRow("Table density", self.density)

        self.sidebar = QCheckBox("Show navigation sidebar")
        self.sidebar.setChecked(bool(settings.get("appearance.sidebar_visible", True)))
        self.sidebar.toggled.connect(on_sidebar_change)
        form.addRow("Navigation", self.sidebar)
        self.inspector_visible = QCheckBox("Show inspector in Script Library")
        self.inspector_visible.setChecked(bool(settings.get("appearance.inspector_visible", True)))
        self.inspector_visible.toggled.connect(on_inspector_change)
        form.addRow("Inspector", self.inspector_visible)

        self.layout.addWidget(SectionHeading("Appearance"))
        self.layout.addLayout(form)
        self.layout.addWidget(self.code_preview)
        self.hardware_settings = HardwareSettings(
            settings,
            on_hardware_settings_change,
            parent=self,
        )
        self.layout.addWidget(self.hardware_settings.widget)

        self.layout.addWidget(SectionHeading("Editor"))
        editor_form = QFormLayout()
        self.editor_font_size = QSpinBox()
        self.editor_font_size.setRange(10, 24)
        self.editor_font_size.setSuffix(" pt")
        self.editor_font_size.setValue(int(settings.get("editor.font_size", 14)))
        self.editor_font_size.setAccessibleName("Editor font size")
        editor_form.addRow("Font size", self.editor_font_size)
        self.indentation_width = QSpinBox()
        self.indentation_width.setRange(1, 8)
        self.indentation_width.setSuffix(" spaces")
        self.indentation_width.setValue(int(settings.get("editor.indentation_width", 4)))
        self.indentation_width.setAccessibleName("Editor indentation width")
        editor_form.addRow("Indentation width", self.indentation_width)
        self.use_tabs = QCheckBox("Insert tabs instead of spaces")
        self.use_tabs.setChecked(bool(settings.get("editor.use_tabs", False)))
        editor_form.addRow("Indentation", self.use_tabs)

        self.auto_indent = self._editor_checkbox(
            settings, "editor.auto_indent", True, "Automatic indentation"
        )
        editor_form.addRow("New lines", self.auto_indent)
        self.line_wrapping = self._editor_checkbox(
            settings, "editor.line_wrapping", False, "Wrap long lines"
        )
        editor_form.addRow("Line wrapping", self.line_wrapping)
        self.line_numbers = self._editor_checkbox(
            settings, "editor.show_line_numbers", True, "Show line numbers"
        )
        editor_form.addRow("Line numbers", self.line_numbers)
        self.current_line = self._editor_checkbox(
            settings, "editor.highlight_current_line", True, "Highlight current line"
        )
        editor_form.addRow("Current line", self.current_line)
        self.whitespace = self._editor_checkbox(
            settings, "editor.show_whitespace", False, "Show tabs and spaces"
        )
        editor_form.addRow("Whitespace", self.whitespace)
        self.autosave_enabled = self._editor_checkbox(
            settings, "editor.autosave_enabled", True, "Autosave unsaved drafts"
        )
        editor_form.addRow("Autosave", self.autosave_enabled)
        self.autosave_interval = QSpinBox()
        self.autosave_interval.setRange(5, 3600)
        self.autosave_interval.setSuffix(" seconds")
        self.autosave_interval.setValue(int(settings.get("editor.autosave_interval_seconds", 30)))
        self.autosave_interval.setAccessibleName("Autosave interval")
        editor_form.addRow("Autosave interval", self.autosave_interval)
        self.restore_session = self._editor_checkbox(
            settings, "editor.restore_session", True, "Restore tabs and cursor positions"
        )
        editor_form.addRow("Session restoration", self.restore_session)
        self.library_sort = QComboBox()
        for label, value in (
            ("Last modified", "modified_desc"),
            ("Name, A to Z", "name_asc"),
            ("Classification", "classification_asc"),
        ):
            self.library_sort.addItem(label, value)
        self.library_sort.setCurrentIndex(
            max(
                0, self.library_sort.findData(settings.get("library.default_sort", "modified_desc"))
            )
        )
        self.library_sort.currentIndexChanged.connect(
            lambda index: settings.set("library.default_sort", self.library_sort.itemData(index))
        )
        editor_form.addRow("Default library sorting", self.library_sort)
        self.layout.addLayout(editor_form)

        self.layout.addWidget(SectionHeading("Chronicle history and comparison"))
        chronicle_form = QFormLayout()
        self.chronicle_mode = QComboBox()
        self.chronicle_mode.addItem("Side-by-side", "side-by-side")
        self.chronicle_mode.addItem("Inline", "inline")
        self.chronicle_mode.setCurrentIndex(
            max(
                0,
                self.chronicle_mode.findData(
                    settings.get("chronicle.comparison_mode", "side-by-side")
                ),
            )
        )
        self.chronicle_mode.currentIndexChanged.connect(
            lambda index: settings.set(
                "chronicle.comparison_mode", self.chronicle_mode.itemData(index)
            )
        )
        chronicle_form.addRow("Comparison layout", self.chronicle_mode)
        self.chronicle_context = QSpinBox()
        self.chronicle_context.setRange(0, 100)
        self.chronicle_context.setSuffix(" lines")
        self.chronicle_context.setValue(int(settings.get("chronicle.context_lines", 3)))
        self.chronicle_context.setAccessibleName("Chronicle comparison context lines")
        self.chronicle_context.valueChanged.connect(
            lambda value: settings.set("chronicle.context_lines", value)
        )
        chronicle_form.addRow("Comparison context", self.chronicle_context)
        self.chronicle_font_size = QSpinBox()
        self.chronicle_font_size.setRange(8, 24)
        self.chronicle_font_size.setSuffix(" pt")
        self.chronicle_font_size.setValue(int(settings.get("chronicle.font_size", 13)))
        self.chronicle_font_size.setAccessibleName("Chronicle historical text font size")
        self.chronicle_font_size.valueChanged.connect(
            lambda value: settings.set("chronicle.font_size", value)
        )
        chronicle_form.addRow("Historical text size", self.chronicle_font_size)
        retention_keep_latest = QSpinBox()
        retention_keep_latest.setRange(0, 2_147_483_647)
        retention_keep_latest.setSpecialValueText("Keep all revisions")
        retention_keep_latest.setValue(int(settings.get("chronicle.retention_keep_latest", 0)))
        retention_keep_latest.setAccessibleName("Default revision retention preview count")
        retention_keep_latest.valueChanged.connect(
            lambda value: settings.set("chronicle.retention_keep_latest", value)
        )
        chronicle_form.addRow("Retention preview: latest to keep", retention_keep_latest)
        for key, label, default in (
            ("chronicle.ignore_whitespace", "Ignore whitespace in comparisons", False),
            ("chronicle.ignore_case", "Ignore letter case in comparisons", False),
            ("chronicle.character_highlighting", "Highlight character-level changes", True),
            ("chronicle.collapse_unchanged", "Collapse unchanged sections", False),
            ("chronicle.sync_horizontal", "Synchronize horizontal scrolling", False),
            ("chronicle.revision_descending", "Show newest revisions first", True),
        ):
            checkbox = QCheckBox(label)
            checkbox.setChecked(bool(settings.get(key, default)))
            checkbox.setAccessibleName(label)
            checkbox.toggled.connect(lambda checked, setting=key: settings.set(setting, checked))
            setattr(self, key.rsplit(".", 1)[-1], checkbox)
            chronicle_form.addRow(label, checkbox)
        self.layout.addLayout(chronicle_form)

        for key, widget in (
            ("editor.font_size", self.editor_font_size),
            ("editor.indentation_width", self.indentation_width),
            ("editor.autosave_interval_seconds", self.autosave_interval),
        ):
            widget.valueChanged.connect(
                lambda value, setting=key: self._save_editor_setting(
                    setting, value, on_editor_settings_change
                )
            )
        for key, widget in (
            ("editor.use_tabs", self.use_tabs),
            ("editor.auto_indent", self.auto_indent),
            ("editor.line_wrapping", self.line_wrapping),
            ("editor.show_line_numbers", self.line_numbers),
            ("editor.highlight_current_line", self.current_line),
            ("editor.show_whitespace", self.whitespace),
            ("editor.autosave_enabled", self.autosave_enabled),
            ("editor.restore_session", self.restore_session),
        ):
            widget.toggled.connect(
                lambda value, setting=key: self._save_editor_setting(
                    setting, value, on_editor_settings_change
                )
            )
        self.library_sort.currentIndexChanged.connect(lambda _index: on_editor_settings_change())
        reset_button = QPushButton("Reset preferences to defaults")
        reset_button.clicked.connect(
            lambda: self._reset_preferences(
                on_theme_change,
                on_scale_change,
                on_density_change,
                on_sidebar_change,
                on_inspector_change,
                on_editor_settings_change,
            )
        )
        self.layout.addWidget(reset_button)
        self.layout.addWidget(SectionHeading("Storage"))
        storage = QLabel(
            f"Database: {database.path}\n"
            f"Connection: {'Connected' if database.health_check() else 'Unavailable'}\n"
            f"Schema version: {database.schema_version()}"
        )
        storage.setWordWrap(True)
        self.layout.addWidget(storage)
        self.layout.addWidget(SectionHeading("About"))
        about = QPlainTextEdit(
            f"SCARAB {__version__}\n"
            "Python 3.12+ · PySide6 · Qt 6 · SQLite · SQLAlchemy 2 · Alembic\n"
            "Carbon Design System adaptation; not an IBM product or affiliation.\n"
            "Carbon icons and IBM Plex licensing details are in THIRD_PARTY_NOTICES.md."
        )
        about.setReadOnly(True)
        about.setMaximumHeight(120)
        self.layout.addWidget(about)
        self.layout.addStretch(1)

    @staticmethod
    def _editor_checkbox(
        settings: SettingsRepository, key: str, default: bool, label: str
    ) -> QCheckBox:
        checkbox = QCheckBox(label)
        checkbox.setChecked(bool(settings.get(key, default)))
        checkbox.setAccessibleName(label)
        return checkbox

    def _save_editor_setting(
        self, key: str, value: object, on_editor_settings_change: Callable[[], None]
    ) -> None:
        self._settings.set(key, value)
        on_editor_settings_change()

    def _reset_preferences(
        self,
        on_theme_change: Callable[[ThemeName], None],
        on_scale_change: Callable[[int], None],
        on_density_change: Callable[[str], None],
        on_sidebar_change: Callable[[bool], None],
        on_inspector_change: Callable[[bool], None],
        on_editor_settings_change: Callable[[], None],
    ) -> None:
        from PySide6.QtWidgets import QMessageBox

        if (
            QMessageBox.question(
                self,
                "Reset preferences",
                "Reset appearance, editor, and library preferences to their defaults?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        defaults: dict[str, object] = {
            "appearance.theme": ThemeName.GRAY100.value,
            "appearance.scale": 100,
            "appearance.code_font_size": 14,
            "appearance.table_density": "comfortable",
            "appearance.sidebar_visible": True,
            "appearance.inspector_visible": True,
            "library.default_sort": "modified_desc",
            "library.navigator_visible": True,
            "editor.font_size": 14,
            "editor.indentation_width": 4,
            "editor.use_tabs": False,
            "editor.auto_indent": True,
            "editor.line_wrapping": False,
            "editor.show_line_numbers": True,
            "editor.highlight_current_line": True,
            "editor.show_whitespace": False,
            "editor.autosave_enabled": True,
            "editor.autosave_interval_seconds": 30,
            "editor.restore_session": True,
            "chronicle.comparison_mode": "side-by-side",
            "chronicle.context_lines": 3,
            "chronicle.font_size": 13,
            "chronicle.ignore_whitespace": False,
            "chronicle.ignore_case": False,
            "chronicle.character_highlighting": True,
            "chronicle.collapse_unchanged": False,
            "chronicle.sync_horizontal": False,
            "chronicle.revision_descending": True,
            "chronicle.retention_keep_latest": 0,
        }
        for key, value in defaults.items():
            self._settings.set(key, value)
        self.theme.setCurrentIndex(self.theme.findData(ThemeName.GRAY100.value))
        self.scale.setCurrentIndex(self.scale.findData(100))
        self.code_size.setValue(14)
        self.density.setCurrentIndex(self.density.findData("comfortable"))
        self.sidebar.setChecked(True)
        self.inspector_visible.setChecked(True)
        self.editor_font_size.setValue(14)
        self.indentation_width.setValue(4)
        self.use_tabs.setChecked(False)
        self.auto_indent.setChecked(True)
        self.line_wrapping.setChecked(False)
        self.line_numbers.setChecked(True)
        self.current_line.setChecked(True)
        self.whitespace.setChecked(False)
        self.autosave_enabled.setChecked(True)
        self.autosave_interval.setValue(30)
        self.restore_session.setChecked(True)
        self.library_sort.setCurrentIndex(self.library_sort.findData("modified_desc"))
        self.chronicle_mode.setCurrentIndex(self.chronicle_mode.findData("side-by-side"))
        self.chronicle_context.setValue(3)
        self.chronicle_font_size.setValue(13)
        self.ignore_whitespace.setChecked(False)
        self.ignore_case.setChecked(False)
        self.character_highlighting.setChecked(True)
        self.collapse_unchanged.setChecked(False)
        self.sync_horizontal.setChecked(False)
        self.revision_descending.setChecked(True)
        on_theme_change(ThemeName.GRAY100)
        on_scale_change(100)
        on_density_change("comfortable")
        on_sidebar_change(True)
        on_inspector_change(True)
        on_editor_settings_change()

    def _update_code_preview(self, value: int) -> None:
        self._settings.set("appearance.code_font_size", value)
        self.code_preview.setFont(code_font(value))
        self.code_preview.setPlainText(f"Preview text — IBM Plex Mono {value} pt")


class PlaceholderPage(Page):
    def __init__(self, title: str, status: str, icon: str = "document") -> None:
        super().__init__(title, status)
        self.layout.addWidget(EmptyState(f"Not available in {__version__}", status, icon))
        self.layout.addStretch(1)

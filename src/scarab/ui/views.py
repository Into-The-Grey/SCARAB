"""Milestone 0.1 workspace pages."""

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy import select

from scarab.constants import APP_DESCRIPTION
from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.models.classifications import CATEGORIES, RISK_CLASSIFICATIONS
from scarab.models.entities import AuditEvent, CategoryRecord
from scarab.ui.components import EmptyState, SectionHeading
from scarab.ui.themes.spacing import spacing
from scarab.ui.themes.tokens import ThemeName
from scarab.ui.themes.typography import code_font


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


class ScriptLibraryPage(QWidget):
    def __init__(
        self,
        settings: SettingsRepository,
    ) -> None:
        super().__init__()
        self._settings = settings
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setObjectName("librarySplitter")
        self._build_filters()
        self._build_table()
        self._build_inspector()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*(spacing("spacing-05") for _ in range(4)))
        layout.addWidget(self.splitter)
        self.splitter.splitterMoved.connect(self._save_splitter)
        saved = settings.get("library.splitter", [210, 560, 300])
        if (
            isinstance(saved, list)
            and len(saved) == 3
            and all(isinstance(item, int) for item in saved)
        ):
            self.splitter.setSizes(saved)

    def _build_filters(self) -> None:
        panel = QWidget()
        panel.setProperty("role", "panel")
        layout = QVBoxLayout(panel)
        layout.addWidget(SectionHeading("Filters"))
        layout.addWidget(QLabel("Categories"))
        categories = QListWidget()
        categories.addItems([definition.name for definition in CATEGORIES])
        categories.setAccessibleName("Category filters")
        categories.setEnabled(False)
        categories.setToolTip("Filters activate when script records are added.")
        layout.addWidget(categories)
        self.favorite_filter = QCheckBox("Favorites")
        self.favorite_filter.setEnabled(False)
        self.favorite_filter.setToolTip(
            "Favorites become available when script records are introduced."
        )
        layout.addWidget(self.favorite_filter)
        layout.addWidget(QLabel("Risk classification"))
        risk = QComboBox()
        risk.addItem("All classifications")
        risk.addItems([definition.label for definition in RISK_CLASSIFICATIONS])
        risk.setAccessibleName("Risk classification filter")
        risk.setEnabled(False)
        risk.setToolTip("Filters activate when script records are added.")
        layout.addWidget(risk)
        layout.addStretch(1)
        self.splitter.addWidget(panel)

    def _build_table(self) -> None:
        center = QWidget()
        layout = QVBoxLayout(center)
        layout.addWidget(
            SectionHeading("Script Library", "Catalog records are stored locally on this device.")
        )
        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        search_label = QLabel("Search")
        search_label.setBuddy(self.search)
        toolbar.addWidget(search_label)
        self.search.setPlaceholderText("Search by name, platform, or category")
        self.search.setAccessibleName("Search scripts")
        self.search.textChanged.connect(self._filter_rows)
        toolbar.addWidget(self.search, 1)
        self.sort = QComboBox()
        self.sort.addItems(["Name", "Category", "Platform", "Risk classification", "Last modified"])
        self.sort.setAccessibleName("Sort scripts")
        sort_label = QLabel("Sort by")
        sort_label.setBuddy(self.sort)
        toolbar.addWidget(sort_label)
        toolbar.addWidget(self.sort)
        layout.addLayout(toolbar)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            [
                "Name",
                "Category",
                "Platform",
                "Risk classification",
                "Version",
                "Last modified",
                "Status",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAccessibleName("Script library records")
        self.sort.currentIndexChanged.connect(self._sort_by)
        layout.addWidget(self.table, 1)
        self.count_label = QLabel("0 records")
        layout.addWidget(self.count_label)
        self.empty_state = EmptyState(
            "No script records",
            "The catalog is ready. This milestone does not seed demonstration scripts.",
        )
        self.clear_search = QPushButton("Clear search")
        self.clear_search.clicked.connect(self.search.clear)
        self.clear_search.hide()
        layout.addWidget(self.empty_state)
        layout.addWidget(self.clear_search, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.splitter.addWidget(center)

    def _sort_by(self, column: int) -> None:
        sort_columns = {0: 0, 1: 1, 2: 2, 3: 3, 4: 5}
        self.table.sortItems(sort_columns[column], Qt.SortOrder.AscendingOrder)

    def _build_inspector(self) -> None:
        panel = QWidget()
        panel.setProperty("role", "panel")
        layout = QVBoxLayout(panel)
        layout.addWidget(SectionHeading("Inspector"))
        layout.addWidget(
            EmptyState(
                "No record selected", "Select a library record to inspect its metadata and source."
            )
        )
        self.inspector = panel
        self.splitter.addWidget(panel)

    def _filter_rows(self, query: str) -> None:
        query = query.casefold().strip()
        visible_count = 0
        for row in range(self.table.rowCount()):
            match = any(
                item is not None and query in item.text().casefold()
                for column in range(self.table.columnCount())
                if (item := self.table.item(row, column)) is not None
            )
            self.table.setRowHidden(row, not match)
            visible_count += int(match)
        total_count = self.table.rowCount()
        self.count_label.setText(f"{visible_count} results" if query else f"{total_count} records")
        if query and visible_count == 0:
            self.empty_state.heading.setText("No matching records")
            self.empty_state.message.setText(
                f'No script records match "{query}". Clear search or adjust filters.'
            )
            self.clear_search.show()
        else:
            self.empty_state.heading.setText("No script records")
            self.empty_state.message.setText(
                "The catalog is ready. This milestone does not seed demonstration scripts."
            )
            self.clear_search.hide()
        self.empty_state.setVisible(visible_count == 0)

    def _save_splitter(self, *_: object) -> None:
        self._settings.set("library.splitter", self.splitter.sizes())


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
        super().__init__("Audit Logs", "Local audit events for application actions.")
        with database.session_scope() as session:
            events = session.scalars(select(AuditEvent).order_by(AuditEvent.id.desc())).all()
        if not events:
            self.layout.addWidget(
                EmptyState("No audit events", "Application events will appear here as they occur.")
            )
            return
        table = QTableWidget(len(events), 3)
        table.setAccessibleName("SCARAB audit log events")
        table.setHorizontalHeaderLabels(["Time (UTC)", "Event", "Details"])
        for row, event in enumerate(events):
            table.setItem(row, 0, QTableWidgetItem(event.created_at.isoformat()))
            table.setItem(row, 1, QTableWidgetItem(event.event_type))
            table.setItem(row, 2, QTableWidgetItem(event.details))
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.layout.addWidget(table, 1)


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
            "SCARAB 0.1.0\n"
            "Python 3.12+ · PySide6 · Qt 6 · SQLite · SQLAlchemy 2 · Alembic\n"
            "Carbon Design System adaptation; not an IBM product or affiliation.\n"
            "Carbon icons and IBM Plex licensing details are in THIRD_PARTY_NOTICES.md."
        )
        about.setReadOnly(True)
        about.setMaximumHeight(120)
        self.layout.addWidget(about)
        self.layout.addStretch(1)

    def _update_code_preview(self, value: int) -> None:
        self._settings.set("appearance.code_font_size", value)
        self.code_preview.setFont(code_font(value))
        self.code_preview.setPlainText(f"Preview text — IBM Plex Mono {value} pt")


class PlaceholderPage(Page):
    def __init__(self, title: str, status: str, icon: str = "document") -> None:
        super().__init__(title, status)
        self.layout.addWidget(EmptyState("Not available in 0.1.0", status, icon))
        self.layout.addStretch(1)

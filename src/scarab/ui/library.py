"""Model/view repository workspace for ordinary Arduino source records."""

from __future__ import annotations

import base64
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QSortFilterProxyModel, Qt, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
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
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTableView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.models.catalog import ReviewStatus, ScriptRecord, TagRecord
from scarab.models.classifications import RISK_CLASSIFICATIONS, RiskLevel
from scarab.models.entities import CategoryRecord
from scarab.services.catalog import (
    CatalogError,
    CatalogService,
)
from scarab.services.fileio import ScriptFileService, safe_filename
from scarab.services.templates import (
    create_research_from_template,
    create_script_from_template,
    research_templates,
    script_templates,
)
from scarab.ui.components import EmptyState, SectionHeading
from scarab.ui.editor_workspace import EditorWorkspace
from scarab.ui.themes.spacing import spacing
from scarab.ui.themes.tokens import ThemeName

LOGGER = logging.getLogger(__name__)
SORT_ROLE = Qt.ItemDataRole.UserRole + 1
HEADERS = (
    "Name",
    "Category",
    "Platform",
    "Classification",
    "Revision",
    "Last modified",
    "Review status",
)


def _local_time(value: datetime | None) -> str:
    if value is None:
        return "—"
    aware = value.replace(tzinfo=UTC) if value.tzinfo is None else value
    return aware.astimezone().strftime("%Y-%m-%d %H:%M")


class ScriptTableModel(QAbstractTableModel):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[ScriptRecord] = []

    def rowCount(self, parent=None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self.records)

    def columnCount(self, parent=None) -> int:
        return 0 if parent is not None and parent.isValid() else len(HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return HEADERS[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        record = self.records[index.row()]
        values = self.values(record)
        if role == Qt.ItemDataRole.DisplayRole:
            return values[index.column()][0]
        if role == SORT_ROLE:
            return values[index.column()][1]
        if role == Qt.ItemDataRole.UserRole:
            return record.id
        if role == Qt.ItemDataRole.ToolTipRole:
            return record.description or record.name
        return None

    @staticmethod
    def values(record: ScriptRecord) -> tuple[tuple[str, object], ...]:
        risk = next(
            (item.label for item in RISK_CLASSIFICATIONS if int(item.level) == record.risk_level),
            "Unclassified",
        )
        modified = record.modified_at
        sort_modified = (
            (modified.replace(tzinfo=UTC) if modified.tzinfo is None else modified).timestamp()
            if modified
            else 0
        )
        return (
            (record.name, record.name.casefold()),
            (record.category.name, record.category.name.casefold()),
            (record.platform, record.platform.casefold()),
            (risk, record.risk_level if record.risk_level is not None else -1),
            (str(record.current_revision), record.current_revision),
            (_local_time(modified), sort_modified),
            (record.review_status.replace("-", " ").title(), record.review_status),
        )

    def set_records(self, records: list[ScriptRecord]) -> None:
        self.beginResetModel()
        self.records = records
        self.endResetModel()


class RecordInspector(QWidget):
    record_saved = Signal(str)

    def __init__(
        self,
        catalog: CatalogService,
        *,
        theme_provider,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.catalog = catalog
        self._theme_provider = theme_provider
        self._record: ScriptRecord | None = None
        self._tag_boxes: dict[str, QCheckBox] = {}
        self.setProperty("role", "panel")
        outer = QVBoxLayout(self)
        outer.addWidget(SectionHeading("Inspector"))
        self.empty_state = EmptyState(
            "No record selected", "Select one record to view or edit its catalog metadata."
        )
        outer.addWidget(self.empty_state)
        self.form_container = QWidget()
        self.form = QFormLayout(self.form_container)
        self.name = QLineEdit()
        self.description = QLineEdit()
        self.category = QComboBox()
        self.platform = QLineEdit()
        self.language = QLineEdit()
        self.risk = QComboBox()
        self.status = QComboBox()
        self.favorite = QCheckBox("Favorite")
        self.author = QLineEdit()
        self.notes = QLineEdit()
        for label, widget in (
            ("Name", self.name),
            ("Description", self.description),
            ("Category", self.category),
            ("Platform", self.platform),
            ("Language", self.language),
            ("Classification", self.risk),
            ("Review status", self.status),
            ("Author", self.author),
            ("Notes", self.notes),
        ):
            self.form.addRow(label, widget)
        self.form.addRow("", self.favorite)
        self.form.addRow("Tags", self._build_tags_widget())
        self.created_label = QLabel("—")
        self.modified_label = QLabel("—")
        self.revision_label = QLabel("—")
        for label, widget in (
            ("Created", self.created_label),
            ("Modified", self.modified_label),
            ("Revision", self.revision_label),
        ):
            self.form.addRow(label, widget)
        controls = QHBoxLayout()
        self.save_button = QPushButton("Save metadata")
        self.save_button.clicked.connect(self._save)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.clear)
        controls.addWidget(self.save_button)
        controls.addWidget(self.cancel_button)
        self.form.addRow(controls)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.form_container)
        outer.addWidget(scroll, 1)
        self.form_container.hide()
        self.clear()

    def _build_tags_widget(self) -> QWidget:
        self.tags_container = QWidget()
        self.tags_layout = QVBoxLayout(self.tags_container)
        self.tags_layout.setContentsMargins(0, 0, 0, 0)
        self.tags_layout.setSpacing(spacing("spacing-02"))
        return self.tags_container

    def set_record(
        self,
        record: ScriptRecord | None,
        categories: list[CategoryRecord],
        tags: list[TagRecord],
        *,
        read_only: bool = False,
    ) -> None:
        self._record = record
        self.empty_state.setVisible(record is None)
        self.form_container.setVisible(record is not None)
        if record is None:
            return
        self.name.setText(record.name)
        self.description.setText(record.description)
        self.platform.setText(record.platform)
        self.language.setText(record.language)
        self.author.setText(record.author or "")
        self.notes.setText(record.notes)
        self.favorite.setChecked(record.is_favorite)
        self.category.clear()
        for category in categories:
            if not category.restricted:
                self.category.addItem(category.name, category.identifier)
        self.category.setCurrentIndex(max(0, self.category.findData(record.category_id)))
        self.risk.clear()
        self.risk.addItem("Unclassified", None)
        for definition in RISK_CLASSIFICATIONS:
            if int(definition.level) < int(RiskLevel.PURE_MALICE):
                self.risk.addItem(definition.label, int(definition.level))
        self.risk.setCurrentIndex(max(0, self.risk.findData(record.risk_level)))
        self.status.clear()
        for status in (
            ReviewStatus.UNREVIEWED,
            ReviewStatus.PENDING,
            ReviewStatus.REVIEWED,
            ReviewStatus.RESTRICTED,
        ):
            self.status.addItem(status.value.replace("-", " ").title(), status.value)
        self.status.setCurrentIndex(self.status.findData(record.review_status))
        self.created_label.setText(_local_time(record.created_at))
        self.modified_label.setText(_local_time(record.modified_at))
        self.revision_label.setText(str(record.current_revision))
        while self.tags_layout.count():
            item = self.tags_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._tag_boxes.clear()
        assigned = {tag.id for tag in record.tags}
        for tag in tags:
            check = QCheckBox(tag.name)
            check.setChecked(tag.id in assigned)
            check.setAccessibleName(f"Assign tag {tag.name}")
            self.tags_layout.addWidget(check)
            self._tag_boxes[tag.id] = check
        self.tags_layout.addStretch(1)
        for widget in self.form_container.findChildren(QWidget):
            if widget not in (self.form_container, self.tags_container):
                widget.setEnabled(not read_only)
        self.save_button.setEnabled(not read_only)

    def clear(self) -> None:
        self._record = None
        self.empty_state.show()
        self.form_container.hide()

    def _save(self) -> None:
        record = self._record
        if record is None:
            return
        try:
            updated = self.catalog.update_script(
                record.id,
                name=self.name.text(),
                description=self.description.text(),
                category_id=str(self.category.currentData()),
                platform=self.platform.text(),
                language=self.language.text(),
                source_text=record.source_text,
                risk_level=self.risk.currentData(),
                review_status=str(self.status.currentData()),
                notes=self.notes.text(),
                author=self.author.text() or None,
                tag_ids=[
                    identifier for identifier, check in self._tag_boxes.items() if check.isChecked()
                ],
                is_favorite=self.favorite.isChecked(),
                change_summary="Updated metadata in inspector",
            )
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            LOGGER.exception("Could not save inspector metadata for %s", record.id)
            QMessageBox.warning(self, "Metadata save failed", str(error))
            return
        self.record_saved.emit(updated.id)


class BulkOrganizationDialog(QDialog):
    def __init__(
        self,
        categories: list[CategoryRecord],
        tags: list[TagRecord],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Organize selected records")
        self.category = QComboBox()
        self.category.addItem("Keep each current category", None)
        for category in categories:
            if not category.restricted:
                self.category.addItem(category.name, category.identifier)
        self.replace_tags = QCheckBox("Replace each record's tags with the selected tags")
        self.tag_boxes: dict[str, QCheckBox] = {}
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.addRow("Category", self.category)
        layout.addLayout(form)
        layout.addWidget(self.replace_tags)
        for tag in tags:
            check = QCheckBox(tag.name)
            check.setAccessibleName(f"Assign tag {tag.name} to selected records")
            layout.addWidget(check)
            self.tag_boxes[tag.id] = check
        layout.addWidget(
            QLabel(
                "When tag replacement is enabled, unchecked tags are removed from every "
                "selected record."
            )
        )
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @property
    def category_id(self) -> str | None:
        value = self.category.currentData()
        return str(value) if value is not None else None

    @property
    def tag_ids(self) -> list[str] | None:
        if not self.replace_tags.isChecked():
            return None
        return [identifier for identifier, check in self.tag_boxes.items() if check.isChecked()]


class LabelManagementDialog(QDialog):
    def __init__(self, catalog: CatalogService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.catalog = catalog
        self.setWindowTitle("Manage categories and tags")
        self.setMinimumSize(520, 380)
        layout = QVBoxLayout(self)
        from PySide6.QtWidgets import QTabWidget

        tabs = QTabWidget()
        self.categories = QListWidget()
        self.tags = QListWidget()
        tabs.addTab(self.categories, "Categories")
        tabs.addTab(self.tags, "Tags")
        layout.addWidget(tabs)
        buttons = QHBoxLayout()
        for title, callback in (
            ("Add category", self._add_category),
            ("Rename category", self._rename_category),
            ("Delete category", self._delete_category),
            ("Add tag", self._add_tag),
            ("Rename tag", self._rename_tag),
            ("Delete tag", self._delete_tag),
        ):
            button = QPushButton(title)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        close.accepted.connect(self.accept)
        layout.addWidget(close)
        self.refresh()

    def refresh(self) -> None:
        self.categories.clear()
        self.tags.clear()
        for category in self.catalog.list_categories():
            if category.restricted:
                continue
            item = QListWidgetItem(category.name)
            item.setData(Qt.ItemDataRole.UserRole, category.identifier)
            item.setToolTip(category.description)
            self.categories.addItem(item)
        for tag in self.catalog.list_tags():
            item = QListWidgetItem(tag.name)
            item.setData(Qt.ItemDataRole.UserRole, tag.id)
            item.setToolTip(tag.description)
            self.tags.addItem(item)

    def _add_category(self) -> None:
        name, accepted = QInputDialog.getText(self, "Add category", "Category name:")
        if not accepted:
            return
        try:
            self.catalog.create_category(name)
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Category creation failed", str(error))
            return
        self.refresh()

    def _rename_category(self) -> None:
        item = self.categories.currentItem()
        if item is None:
            return
        name, accepted = QInputDialog.getText(
            self, "Rename category", "Category name:", text=item.text()
        )
        if not accepted:
            return
        try:
            identifier = str(item.data(Qt.ItemDataRole.UserRole))
            category = next(
                (
                    entry
                    for entry in self.catalog.list_categories()
                    if entry.identifier == identifier
                ),
                None,
            )
            description = category.description if category is not None else ""
            self.catalog.rename_category(identifier, name, description)
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Category update failed", str(error))
            return
        self.refresh()

    def _delete_category(self) -> None:
        item = self.categories.currentItem()
        if item is None:
            return
        if (
            QMessageBox.question(
                self,
                "Delete category",
                f'Delete the category "{item.text()}"?',
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            self.catalog.delete_category(str(item.data(Qt.ItemDataRole.UserRole)))
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Category deletion failed", str(error))
            return
        self.refresh()

    def _add_tag(self) -> None:
        name, accepted = QInputDialog.getText(self, "Add tag", "Tag name:")
        if not accepted:
            return
        try:
            self.catalog.create_tag(name)
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Tag creation failed", str(error))
            return
        self.refresh()

    def _rename_tag(self) -> None:
        item = self.tags.currentItem()
        if item is None:
            return
        name, accepted = QInputDialog.getText(self, "Rename tag", "Tag name:", text=item.text())
        if not accepted:
            return
        try:
            self.catalog.rename_tag(str(item.data(Qt.ItemDataRole.UserRole)), name)
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Tag update failed", str(error))
            return
        self.refresh()

    def _delete_tag(self) -> None:
        item = self.tags.currentItem()
        if item is None:
            return
        if (
            QMessageBox.question(
                self,
                "Delete tag",
                f'Delete the tag "{item.text()}" from the catalog?',
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            self.catalog.delete_tag(str(item.data(Qt.ItemDataRole.UserRole)))
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Tag deletion failed", str(error))
            return
        self.refresh()


class ScriptLibraryPage(QWidget):
    research_record_created = Signal(str)

    def __init__(
        self,
        settings: SettingsRepository,
        catalog: CatalogService,
        database: DatabaseManager,
        theme_provider,
    ) -> None:
        super().__init__()
        self._settings = settings
        self.catalog = catalog
        self.database = database
        self.file_service = ScriptFileService(catalog, database)
        self.theme_provider = theme_provider
        self._navigator_key = "all"
        self._navigator_value: str | None = None
        self._categories: list[CategoryRecord] = []
        self._tags: list[TagRecord] = []
        self._all_records: list[ScriptRecord] = []
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(250)
        self._search_timer.timeout.connect(self._apply_filters)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("librarySplitter")
        self.splitter.setChildrenCollapsible(False)
        self.left_panel = self._build_navigator()
        self.center_panel = self._build_center()
        self.inspector = RecordInspector(
            catalog, theme_provider=theme_provider, parent=self.splitter
        )
        self.inspector.record_saved.connect(self._inspector_saved)
        self.splitter.addWidget(self.left_panel)
        self.splitter.addWidget(self.center_panel)
        self.splitter.addWidget(self.inspector)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.splitterMoved.connect(self._save_splitter)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*(spacing("spacing-05") for _ in range(4)))
        layout.addWidget(self.splitter)
        self._restore_splitter()
        navigator_visible = bool(settings.get("library.navigator_visible", True))
        self.left_panel.setVisible(navigator_visible)
        self.navigator_button.setText("Hide navigator" if navigator_visible else "Show navigator")
        self.inspector.setVisible(bool(settings.get("appearance.inspector_visible", True)))
        self.refresh()

    def _build_navigator(self) -> QWidget:
        panel = QWidget()
        panel.setProperty("role", "panel")
        layout = QVBoxLayout(panel)
        layout.addWidget(SectionHeading("Library navigator"))
        self.navigator = QTreeWidget()
        self.navigator.setHeaderHidden(True)
        self.navigator.setAccessibleName("Library views and filters")
        self.navigator.itemSelectionChanged.connect(self._navigator_changed)
        layout.addWidget(self.navigator, 1)
        return panel

    def _build_center(self) -> QWidget:
        center = QWidget()
        layout = QVBoxLayout(center)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(spacing("spacing-03"))
        layout.addWidget(
            SectionHeading(
                "Script Library",
                "Ordinary Arduino records are stored locally. "
                "Imported source is unreviewed and inert.",
            )
        )

        search_row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setAccessibleName("Search script records")
        self.search.setPlaceholderText("Search name, description, tags, category, notes, or source")
        search_label = QLabel("Search")
        search_label.setBuddy(self.search)
        search_row.addWidget(search_label)
        search_row.addWidget(self.search, 1)
        self.search.textChanged.connect(lambda: self._search_timer.start())
        search_row.addWidget(QLabel("Category"))
        self.category_filter = QComboBox()
        self.category_filter.setAccessibleName("Filter by category")
        search_row.addWidget(self.category_filter)
        search_row.addWidget(QLabel("Platform"))
        self.platform_filter = QComboBox()
        self.platform_filter.setAccessibleName("Filter by platform")
        search_row.addWidget(self.platform_filter)
        search_row.addWidget(QLabel("Classification"))
        self.risk_filter = QComboBox()
        self.risk_filter.setAccessibleName("Filter by classification")
        search_row.addWidget(self.risk_filter)
        layout.addLayout(search_row)

        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Tag"))
        self.tag_filter = QComboBox()
        self.tag_filter.setAccessibleName("Filter by tag")
        filter_row.addWidget(self.tag_filter)
        filter_row.addWidget(QLabel("Review status"))
        self.review_filter = QComboBox()
        self.review_filter.setAccessibleName("Filter by review status")
        filter_row.addWidget(self.review_filter)
        self.favorite_filter = QCheckBox("Favorites only")
        self.favorite_filter.setAccessibleName("Filter favorite records")
        filter_row.addWidget(self.favorite_filter)
        filter_row.addWidget(QLabel("Modified"))
        self.date_filter = QComboBox()
        self.date_filter.addItem("Any time", None)
        self.date_filter.addItem("Last 7 days", 7)
        self.date_filter.addItem("Last 30 days", 30)
        self.date_filter.addItem("Last 90 days", 90)
        self.date_filter.setAccessibleName("Filter by modification date")
        filter_row.addWidget(self.date_filter)
        clear_filters = QPushButton("Clear filters")
        clear_filters.clicked.connect(self.clear_filters)
        filter_row.addWidget(clear_filters)
        manage_labels = QPushButton("Manage categories and tags")
        manage_labels.clicked.connect(self._manage_labels)
        filter_row.addWidget(manage_labels)
        layout.addLayout(filter_row)
        for control in (
            self.category_filter,
            self.platform_filter,
            self.risk_filter,
            self.tag_filter,
            self.review_filter,
            self.date_filter,
        ):
            control.currentIndexChanged.connect(lambda: self._search_timer.start())
        self.favorite_filter.toggled.connect(lambda: self._search_timer.start())

        actions = QHBoxLayout()
        self.navigator_button = QPushButton("Hide navigator")
        self.navigator_button.setAccessibleName("Collapse or expand library navigator")
        self.navigator_button.clicked.connect(self._toggle_navigator)
        actions.addWidget(self.navigator_button)
        self.new_button = QPushButton("New sketch")
        self.new_button.clicked.connect(self.new_record)
        actions.addWidget(self.new_button)
        template_button = QPushButton("New from template")
        template_button.clicked.connect(self.new_from_template)
        actions.addWidget(template_button)
        import_button = QPushButton("Import .ino")
        import_button.clicked.connect(self.import_ino)
        actions.addWidget(import_button)
        export_button = QPushButton("Export .ino")
        export_button.clicked.connect(self.export_ino)
        actions.addWidget(export_button)
        actions.addStretch(1)
        self.favorite_button = QPushButton("Favorite / unfavorite")
        self.favorite_button.clicked.connect(self._toggle_favorite)
        actions.addWidget(self.favorite_button)
        self.chronicle_button = QPushButton("Chronicle history")
        self.chronicle_button.setAccessibleName("Open selected record history and comparison")
        self.chronicle_button.clicked.connect(self.open_chronicle)
        actions.addWidget(self.chronicle_button)
        self.organize_button = QPushButton("Organize selected")
        self.organize_button.clicked.connect(self._organize_selected)
        actions.addWidget(self.organize_button)
        self.duplicate_button = QPushButton("Duplicate")
        self.duplicate_button.clicked.connect(self.duplicate_selected)
        actions.addWidget(self.duplicate_button)
        self.archive_button = QPushButton("Archive")
        self.archive_button.clicked.connect(self.archive_selected)
        actions.addWidget(self.archive_button)
        self.unarchive_button = QPushButton("Unarchive")
        self.unarchive_button.clicked.connect(self.unarchive_selected)
        actions.addWidget(self.unarchive_button)
        self.trash_button = QPushButton("Move to Trash")
        self.trash_button.clicked.connect(self.trash_selected)
        actions.addWidget(self.trash_button)
        self.restore_button = QPushButton("Restore")
        self.restore_button.clicked.connect(self.restore_selected)
        actions.addWidget(self.restore_button)
        self.permanent_delete_button = QPushButton("Delete permanently")
        self.permanent_delete_button.clicked.connect(self.permanently_delete_selected)
        actions.addWidget(self.permanent_delete_button)
        layout.addLayout(actions)

        self.table_model = ScriptTableModel()
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.table_model)
        self.proxy.setSortRole(SORT_ROLE)
        self.proxy.setDynamicSortFilter(True)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setAccessibleName("Script library records")
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.doubleClicked.connect(self._open_selected)
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)
        header = self.table.horizontalHeader()
        header.setSectionsMovable(True)
        header.setStretchLastSection(True)
        header.sectionResized.connect(self._save_header_state)
        header.sectionMoved.connect(self._save_header_state)

        self.count_label = QLabel("0 records")
        self.count_label.setAccessibleName("Visible script record count")
        self.empty_state = EmptyState(
            "No script records",
            "Create a sketch or choose a benign template to start the local catalog.",
        )
        self.clear_search = QPushButton("Clear search and filters")
        self.clear_search.clicked.connect(self.clear_filters)
        self.clear_search.hide()
        vertical = QSplitter(Qt.Orientation.Vertical)
        repository_area = QWidget()
        repository_layout = QVBoxLayout(repository_area)
        repository_layout.setContentsMargins(0, 0, 0, 0)
        repository_layout.addWidget(self.table, 1)
        repository_layout.addWidget(self.count_label)
        repository_layout.addWidget(self.empty_state, 1)
        repository_layout.addWidget(self.clear_search, alignment=Qt.AlignmentFlag.AlignHCenter)
        vertical.addWidget(repository_area)
        self.editor_workspace = EditorWorkspace(
            self.catalog,
            self._settings,
            self.theme_provider,
            parent=vertical,
        )
        vertical.addWidget(self.editor_workspace)
        vertical.setStretchFactor(0, 3)
        vertical.setStretchFactor(1, 2)
        vertical.setSizes([440, 300])
        layout.addWidget(vertical, 1)
        self._restore_table_state()
        if not self._settings.get("library.table_header_state"):
            default_sort = self._settings.get("library.default_sort", "modified_desc")
            column, order = {
                "name_asc": (0, Qt.SortOrder.AscendingOrder),
                "classification_asc": (3, Qt.SortOrder.AscendingOrder),
            }.get(default_sort, (5, Qt.SortOrder.DescendingOrder))
            self.table.sortByColumn(column, order)
        self._fill_filter_combos()
        self._update_action_state()
        return center

    def refresh(self, *, select_id: str | None = None) -> None:
        self._all_records = self.catalog.list_scripts(sort_by="modified_at", descending=True)
        self._categories = self.catalog.list_categories()
        self._tags = self.catalog.list_tags()
        self._refresh_navigator()
        self._fill_filter_combos()
        self._apply_filters()
        if select_id:
            for row, record in enumerate(self.table_model.records):
                if record.id == select_id:
                    proxy_index = self.proxy.mapFromSource(self.table_model.index(row, 0))
                    self.table.selectRow(proxy_index.row())
                    break

    def clear_filters(self) -> None:
        self.search.clear()
        self._navigator_key = "all"
        self._navigator_value = None
        self.navigator.clearSelection()
        for combo in (
            self.category_filter,
            self.platform_filter,
            self.risk_filter,
            self.tag_filter,
            self.review_filter,
            self.date_filter,
        ):
            combo.setCurrentIndex(0)
        self.favorite_filter.setChecked(False)
        self._apply_filters()

    def set_inspector_visible(self, visible: bool) -> None:
        self._settings.set("appearance.inspector_visible", visible)
        self.inspector.setVisible(visible)

    def apply_theme(self, theme: ThemeName) -> None:
        self.editor_workspace.apply_theme(theme)

    def apply_editor_preferences(self) -> None:
        self.editor_workspace.apply_preferences()

    def prepare_close(self) -> bool:
        return self.editor_workspace.prepare_close()

    def open_selected(self) -> None:
        if self._selected_records():
            self._open_selected()
            return
        records = self.catalog.list_scripts()
        if not records:
            QMessageBox.information(self, "Open record", "The library has no script records yet.")
            return
        selected, accepted = QInputDialog.getItem(
            self,
            "Open record",
            "Choose a script record:",
            [record.name for record in records],
            0,
            False,
        )
        if accepted:
            self._open_by_id(records[[record.name for record in records].index(selected)].id)

    def _refresh_navigator(self) -> None:
        archived = self.catalog.list_scripts(archived=True)
        trashed = self.catalog.list_scripts(trash=True)
        now = datetime.now(UTC)
        opened_cutoff = now - timedelta(days=30)
        modified_cutoff = now - timedelta(days=30)
        opened = sum(
            record.last_opened_at is not None
            and (
                record.last_opened_at.replace(tzinfo=UTC)
                if record.last_opened_at.tzinfo is None
                else record.last_opened_at
            )
            >= opened_cutoff
            for record in self._all_records
        )
        favorites = sum(record.is_favorite for record in self._all_records)
        drafts = sum(record.is_draft for record in self._all_records)
        modified = sum(
            (
                record.modified_at.replace(tzinfo=UTC)
                if record.modified_at.tzinfo is None
                else record.modified_at
            )
            >= modified_cutoff
            for record in self._all_records
        )
        self.navigator.clear()
        selectable: list[QTreeWidgetItem] = []
        for label, key, count in (
            ("All records", "all", len(self._all_records)),
            ("Favorites", "favorites", favorites),
            ("Recently opened", "recently-opened", opened),
            ("Recently modified", "recently-modified", modified),
            ("Drafts", "drafts", drafts),
            ("Archived", "archived", len(archived)),
            ("Trash", "trash", len(trashed)),
        ):
            selectable.append(self._add_navigator_item(None, label, key, None, count))
        categories = self._add_navigator_item(None, "Categories", "group", None)
        for category in self._categories:
            if category.restricted:
                continue
            count = sum(record.category_id == category.identifier for record in self._all_records)
            selectable.append(
                self._add_navigator_item(
                    categories, category.name, "category", category.identifier, count
                )
            )
        tags_root = self._add_navigator_item(None, "Tags", "group", None)
        tag_ids_by_record = {
            record.id: {tag.id for tag in record.tags} for record in self._all_records
        }
        for tag in self._tags:
            count = sum(tag.id in assigned for assigned in tag_ids_by_record.values())
            selectable.append(self._add_navigator_item(tags_root, tag.name, "tag", tag.id, count))
        categories.setExpanded(True)
        tags_root.setExpanded(True)
        for item in selectable:
            if item.data(0, Qt.ItemDataRole.UserRole) == (
                self._navigator_key,
                self._navigator_value,
            ):
                item.setSelected(True)
                break

    def _add_navigator_item(
        self,
        parent: QTreeWidgetItem | None,
        label: str,
        key: str,
        value: str | None,
        count: int | None = None,
    ) -> QTreeWidgetItem:
        suffix = f" ({count})" if count is not None else ""
        item = QTreeWidgetItem([label + suffix])
        item.setData(0, Qt.ItemDataRole.UserRole, (key, value))
        if parent is None:
            self.navigator.addTopLevelItem(item)
        else:
            parent.addChild(item)
        return item

    def _fill_filter_combos(self) -> None:
        current_category = (
            self.category_filter.currentData() if hasattr(self, "category_filter") else None
        )
        self.category_filter.clear()
        self.category_filter.addItem("Any category", None)
        for category in self._categories:
            if not category.restricted:
                self.category_filter.addItem(category.name, category.identifier)
        self.category_filter.setCurrentIndex(
            max(0, self.category_filter.findData(current_category))
        )

        current_platform = (
            self.platform_filter.currentData() if hasattr(self, "platform_filter") else None
        )
        self.platform_filter.clear()
        self.platform_filter.addItem("Any platform", None)
        for platform in sorted({record.platform for record in self._all_records}, key=str.casefold):
            self.platform_filter.addItem(platform, platform)
        self.platform_filter.setCurrentIndex(
            max(0, self.platform_filter.findData(current_platform))
        )

        risk_current = self.risk_filter.currentData() if hasattr(self, "risk_filter") else None
        self.risk_filter.clear()
        self.risk_filter.addItem("Any classification", None)
        self.risk_filter.addItem("Unclassified", "unclassified")
        for definition in RISK_CLASSIFICATIONS:
            if int(definition.level) < int(RiskLevel.PURE_MALICE):
                self.risk_filter.addItem(definition.label, int(definition.level))
        self.risk_filter.setCurrentIndex(max(0, self.risk_filter.findData(risk_current)))

        tag_current = self.tag_filter.currentData() if hasattr(self, "tag_filter") else None
        self.tag_filter.clear()
        self.tag_filter.addItem("Any tag", None)
        for tag in self._tags:
            self.tag_filter.addItem(tag.name, tag.id)
        self.tag_filter.setCurrentIndex(max(0, self.tag_filter.findData(tag_current)))

        status_current = (
            self.review_filter.currentData() if hasattr(self, "review_filter") else None
        )
        self.review_filter.clear()
        self.review_filter.addItem("Any status", None)
        for status in (
            ReviewStatus.UNREVIEWED,
            ReviewStatus.PENDING,
            ReviewStatus.REVIEWED,
            ReviewStatus.RESTRICTED,
        ):
            self.review_filter.addItem(status.value.replace("-", " ").title(), status.value)
        self.review_filter.setCurrentIndex(max(0, self.review_filter.findData(status_current)))

    def _apply_filters(self) -> None:
        category_id = self.category_filter.currentData()
        tag_id = self.tag_filter.currentData()
        favorite = True if self.favorite_filter.isChecked() else None
        query = self.search.text()
        if self._navigator_key == "favorites":
            favorite = True
        if self._navigator_key == "category":
            if category_id and category_id != self._navigator_value:
                self.table_model.set_records([])
                self._update_empty_state(query)
                return
            category_id = self._navigator_value
        if self._navigator_key == "tag":
            if tag_id and tag_id != self._navigator_value:
                self.table_model.set_records([])
                self._update_empty_state(query)
                return
            tag_id = self._navigator_value
        if self._navigator_key == "favorites":
            favorite = True
        archived = self._navigator_key == "archived"
        trash = self._navigator_key == "trash"
        drafts_only = self._navigator_key == "drafts"
        modified_after = None
        days = self.date_filter.currentData()
        if days:
            modified_after = datetime.now(UTC) - timedelta(days=int(days))
        if self._navigator_key == "recently-modified":
            modified_after = datetime.now(UTC) - timedelta(days=30)
        sort_index = self.table.horizontalHeader().sortIndicatorSection()
        sort_field = {
            0: "name",
            2: "platform",
            4: "current_revision",
            5: "modified_at",
        }.get(sort_index, "modified_at")
        try:
            records = self.catalog.list_scripts(
                query=query,
                category_id=category_id,
                platform=self.platform_filter.currentData(),
                risk_level=(
                    None
                    if self.risk_filter.currentData() in (None, "unclassified")
                    else self.risk_filter.currentData()
                ),
                review_status=self.review_filter.currentData(),
                favorite=favorite,
                tag_id=tag_id,
                modified_after=modified_after,
                archived=archived,
                trash=trash,
                drafts_only=drafts_only,
                sort_by=sort_field,
                descending=self.table.horizontalHeader().sortIndicatorOrder()
                == Qt.SortOrder.DescendingOrder,
            )
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            LOGGER.exception("Could not filter script catalog")
            QMessageBox.warning(self, "Search failed", str(error))
            return
        if self.risk_filter.currentData() == "unclassified":
            records = [record for record in records if record.risk_level is None]
        if self._navigator_key == "recently-opened":
            cutoff = datetime.now(UTC) - timedelta(days=30)
            records = [
                record
                for record in records
                if record.last_opened_at is not None
                and (
                    record.last_opened_at.replace(tzinfo=UTC)
                    if record.last_opened_at.tzinfo is None
                    else record.last_opened_at
                )
                >= cutoff
            ]
            records.sort(key=lambda record: record.last_opened_at or datetime.min, reverse=True)
        self.table_model.set_records(records)
        self.count_label.setText(f"{len(records)} result" + ("" if len(records) == 1 else "s"))
        self._update_empty_state(query)
        self._update_action_state()
        if self.table.selectionModel() is not None:
            self.table.selectionModel().clearSelection()
        self.inspector.clear()

    def _update_empty_state(self, query: str) -> None:
        no_records = not query and not self._all_records and self._navigator_key == "all"
        if no_records:
            self.empty_state.heading.setText("No script records")
            self.empty_state.message.setText(
                "Create a sketch or choose a benign template to start the local catalog."
            )
        else:
            self.empty_state.heading.setText("No matching records")
            message = (
                f'No script records match "{query}". Clear search or adjust filters.'
                if query
                else "No records match the current filters. Clear filters or choose another view."
            )
            self.empty_state.message.setText(message)
        self.empty_state.setVisible(self.table_model.rowCount() == 0)
        self.clear_search.setVisible(bool(query) and self.table_model.rowCount() == 0)
        self.table.setVisible(self.table_model.rowCount() > 0)

    def _navigator_changed(self) -> None:
        items = self.navigator.selectedItems()
        if not items:
            return
        key, value = items[0].data(0, Qt.ItemDataRole.UserRole)
        if key == "group":
            return
        self._navigator_key = key
        self._navigator_value = value
        self._apply_filters()

    def _selection_changed(self, *_: object) -> None:
        records = self._selected_records()
        selected = records[0] if len(records) == 1 else None
        read_only = selected is not None and (
            self._navigator_key == "trash" or selected.is_archived
        )
        self.inspector.set_record(selected, self._categories, self._tags, read_only=read_only)
        self._update_action_state()

    def _selected_records(self) -> list[ScriptRecord]:
        selection = self.table.selectionModel()
        if selection is None:
            return []
        rows = sorted({index.row() for index in selection.selectedRows()})
        return [
            self.table_model.records[self.proxy.mapToSource(self.proxy.index(row, 0)).row()]
            for row in rows
        ]

    def _update_action_state(self) -> None:
        records = self._selected_records() if hasattr(self, "table") else []
        has_selection = bool(records)
        is_trash = self._navigator_key == "trash"
        self.duplicate_button.setEnabled(has_selection and not is_trash)
        self.archive_button.setEnabled(has_selection and not is_trash)
        self.unarchive_button.setEnabled(has_selection and self._navigator_key == "archived")
        self.trash_button.setEnabled(has_selection and not is_trash)
        self.favorite_button.setEnabled(has_selection and not is_trash)
        self.chronicle_button.setEnabled(len(records) == 1)
        self.organize_button.setEnabled(
            has_selection and not is_trash and not any(record.is_archived for record in records)
        )
        self.restore_button.setEnabled(has_selection and is_trash)
        self.permanent_delete_button.setEnabled(has_selection and is_trash)

    def open_chronicle(self) -> None:
        records = self._selected_records()
        if len(records) != 1:
            QMessageBox.information(
                self, "Chronicle history", "Select one script record to view its history."
            )
            return
        from scarab.ui.chronicle import ChronicleDialog

        record = records[0]
        try:
            dialog = ChronicleDialog(
                self.database,
                self.catalog,
                "script",
                record.id,
                self._settings,
                self.theme_provider,
                self,
                allow_restore=not self.editor_workspace.has_unsaved_changes(record.id),
            )
        except (CatalogError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Chronicle history unavailable", str(error))
            return
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.editor_workspace.refresh_record(record.id, reload_source=True)
            self.refresh(select_id=record.id)

    def _open_selected(self, *_: object) -> None:
        records = self._selected_records()
        if not records:
            return
        try:
            editor = self.editor_workspace.open_script(records[0].id)
        except (CatalogError, SQLAlchemyError, ValueError) as error:
            QMessageBox.warning(self, "Could not open script", str(error))
            return
        editor.setFocus()

    def new_record(self) -> None:
        try:
            record = create_script_from_template(
                self.catalog, "empty-sketch", name="Untitled Arduino sketch"
            )
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Could not create sketch", str(error))
            return
        self.refresh(select_id=record.id)
        self._open_by_id(record.id)

    def new_from_template(self) -> None:
        templates = [(item.name, "script", item.identifier) for item in script_templates()] + [
            (item.title, "research", item.identifier) for item in research_templates()
        ]
        names = [name for name, _kind, _identifier in templates]
        selected, accepted = QInputDialog.getItem(
            self, "New from template", "Choose a built-in template:", names, 0, False
        )
        if not accepted:
            return
        _name, kind, identifier = templates[names.index(selected)]
        try:
            if kind == "script":
                record = create_script_from_template(self.catalog, identifier)
                self.refresh(select_id=record.id)
                self._open_by_id(record.id)
            else:
                record = create_research_from_template(self.catalog, identifier)
                self.research_record_created.emit(record.id)
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Template creation failed", str(error))

    def duplicate_selected(self) -> None:
        records = self._selected_records()
        if len(records) != 1:
            return
        try:
            duplicate = self.catalog.duplicate_script(records[0].id)
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Could not duplicate record", str(error))
            return
        self.refresh(select_id=duplicate.id)
        self._open_by_id(duplicate.id)

    def _organize_selected(self) -> None:
        records = self._selected_records()
        if not records or any(record.is_archived for record in records):
            return
        dialog = BulkOrganizationDialog(self._categories, self._tags, self)
        if not dialog.exec():
            return
        try:
            for record in records:
                self.catalog.update_script(
                    record.id,
                    name=record.name,
                    description=record.description,
                    category_id=dialog.category_id or record.category_id,
                    platform=record.platform,
                    language=record.language,
                    source_text=record.source_text,
                    risk_level=record.risk_level,
                    review_status=record.review_status,
                    notes=record.notes,
                    author=record.author,
                    tag_ids=dialog.tag_ids,
                    change_summary="Updated category and tags from bulk organization",
                )
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            LOGGER.exception("Could not organize selected script records")
            QMessageBox.warning(self, "Organization failed", str(error))
            self.refresh()
            return
        self.refresh()

    def archive_selected(self) -> None:
        for record in self._selected_records():
            try:
                self.catalog.archive_script(record.id)
            except (CatalogError, ValueError, SQLAlchemyError) as error:
                QMessageBox.warning(self, "Could not archive record", str(error))
                return
        self.refresh()

    def unarchive_selected(self) -> None:
        for record in self._selected_records():
            try:
                self.catalog.unarchive_script(record.id)
            except (CatalogError, ValueError, SQLAlchemyError) as error:
                QMessageBox.warning(self, "Could not unarchive record", str(error))
                return
        self.refresh()

    def trash_selected(self) -> None:
        records = self._selected_records()
        if (
            not records
            or QMessageBox.question(
                self,
                "Move records to Trash",
                f"Move {len(records)} selected record(s) to Trash?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        for record in records:
            try:
                self.catalog.soft_delete_script(record.id)
            except (CatalogError, ValueError, SQLAlchemyError) as error:
                QMessageBox.warning(self, "Could not move record to Trash", str(error))
                return
        self.refresh()

    def restore_selected(self) -> None:
        for record in self._selected_records():
            try:
                self.catalog.restore_script(record.id)
            except (CatalogError, ValueError, SQLAlchemyError) as error:
                QMessageBox.warning(self, "Could not restore record", str(error))
                return
        self.refresh()

    def permanently_delete_selected(self) -> None:
        records = self._selected_records()
        if (
            not records
            or QMessageBox.warning(
                self,
                "Permanently delete records",
                "This permanently deletes the selected record(s) and their revision history. "
                "This action cannot be undone. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        for record in records:
            try:
                self.catalog.permanently_delete_script(record.id)
            except (CatalogError, ValueError, SQLAlchemyError) as error:
                QMessageBox.warning(self, "Could not permanently delete record", str(error))
                return
        self.refresh()

    def import_ino(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, "Import Arduino sketch", "", "Arduino sketches (*.ino)"
        )
        if not filename:
            return
        try:
            identifier = self.file_service.import_ino(Path(filename))
        except (OSError, UnicodeError, ValueError, CatalogError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Import failed", str(error))
            return
        self.refresh(select_id=identifier)

    def export_ino(self) -> None:
        records = self._selected_records()
        if len(records) != 1:
            QMessageBox.information(self, "Export sketch", "Select one ordinary script record.")
            return
        default = safe_filename(records[0].name) + ".ino"
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export Arduino sketch", default, "Arduino sketches (*.ino)"
        )
        if not filename:
            return
        path = Path(filename)
        overwrite = path.exists()
        if (
            overwrite
            and QMessageBox.question(
                self,
                "Overwrite file",
                f'"{path.name}" already exists. Replace it?',
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            self.file_service.export_ino(records[0].id, path, overwrite=overwrite)
        except (OSError, ValueError, CatalogError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Export failed", str(error))

    def _manage_labels(self) -> None:
        dialog = LabelManagementDialog(self.catalog, self)
        dialog.exec()
        self.refresh()

    def _inspector_saved(self, identifier: str) -> None:
        self.editor_workspace.refresh_record(identifier)
        self.refresh(select_id=identifier)

    def _open_by_id(self, identifier: str) -> None:
        try:
            self.editor_workspace.open_script(identifier)
        except (CatalogError, SQLAlchemyError, ValueError) as error:
            QMessageBox.warning(self, "Could not open script", str(error))

    def _show_context_menu(self, position) -> None:
        index = self.table.indexAt(position)
        if index.isValid() and not self.table.selectionModel().isRowSelected(
            index.row(), index.parent()
        ):
            self.table.selectRow(index.row())
        menu = QMenu(self)
        for title, callback in (
            ("Open in editor", self._open_selected),
            ("Duplicate", self.duplicate_selected),
            ("Favorite / unfavorite", self._toggle_favorite),
            ("Assign category", self._assign_category),
            ("Assign tags", self._assign_tags),
            ("Archive", self.archive_selected),
            ("Move to Trash", self.trash_selected),
        ):
            action = QAction(title, menu)
            action.triggered.connect(callback)
            menu.addAction(action)
        menu.exec(self.table.viewport().mapToGlobal(position))

    def _toggle_favorite(self) -> None:
        records = self._selected_records()
        for record in records:
            try:
                self.catalog.favorite_script(record.id, not record.is_favorite)
            except (CatalogError, ValueError, SQLAlchemyError) as error:
                QMessageBox.warning(self, "Could not update favorite", str(error))
                return
        self.refresh()

    def _assign_category(self) -> None:
        records = self._selected_records()
        if not records:
            return
        categories = [item for item in self._categories if not item.restricted]
        selected, accepted = QInputDialog.getItem(
            self,
            "Assign category",
            "Choose a category:",
            [category.name for category in categories],
            0,
            False,
        )
        if not accepted:
            return
        category_id = categories[[item.name for item in categories].index(selected)].identifier
        for record in records:
            try:
                self.catalog.update_script(
                    record.id,
                    name=record.name,
                    description=record.description,
                    category_id=category_id,
                    platform=record.platform,
                    language=record.language,
                    source_text=record.source_text,
                    risk_level=record.risk_level,
                    review_status=record.review_status,
                    notes=record.notes,
                    author=record.author,
                    is_favorite=record.is_favorite,
                    tag_ids=[tag.id for tag in record.tags],
                    change_summary="Assigned category",
                )
            except (CatalogError, ValueError, SQLAlchemyError) as error:
                QMessageBox.warning(self, "Could not assign category", str(error))
                return
        self.refresh()

    def _assign_tags(self) -> None:
        records = self._selected_records()
        if not records:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Assign tags")
        layout = QVBoxLayout(dialog)
        checks = []
        common = {tag.id for record in records for tag in record.tags}
        for tag in self._tags:
            check = QCheckBox(tag.name)
            check.setChecked(tag.id in common)
            check.setProperty("tag_id", tag.id)
            checks.append(check)
            layout.addWidget(check)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if not dialog.exec():
            return
        selected = {check.property("tag_id") for check in checks if check.isChecked()}
        for record in records:
            existing = {tag.id for tag in record.tags}
            new_tags = existing | selected
            try:
                self.catalog.assign_tags(record.id, new_tags)
            except (CatalogError, ValueError, SQLAlchemyError) as error:
                QMessageBox.warning(self, "Could not assign tags", str(error))
                return
        self.refresh()

    def _toggle_navigator(self) -> None:
        visible = self.left_panel.isVisible()
        self.left_panel.setVisible(not visible)
        self._settings.set("library.navigator_visible", not visible)
        self.navigator_button.setText("Hide navigator" if not visible else "Show navigator")
        self._save_splitter()

    def _save_splitter(self, *_: object) -> None:
        self._settings.set("library.splitter", self.splitter.sizes())

    def _restore_splitter(self) -> None:
        saved = self._settings.get("library.splitter", [220, 900, 320])
        if (
            isinstance(saved, list)
            and len(saved) == 3
            and all(isinstance(item, int) for item in saved)
        ):
            self.splitter.setSizes(saved)

    def _save_header_state(self, *_: object) -> None:
        state = self.table.horizontalHeader().saveState()
        self._settings.set(
            "library.table_header_state", base64.b64encode(bytes(state)).decode("ascii")
        )

    def _restore_table_state(self) -> None:
        state = self._settings.get("library.table_header_state")
        if isinstance(state, str):
            try:
                self.table.horizontalHeader().restoreState(base64.b64decode(state, validate=True))
            except (ValueError, TypeError):
                LOGGER.warning("Ignoring invalid persisted table header state.")

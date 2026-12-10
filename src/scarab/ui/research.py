"""Documentation-only editor and list for restricted research records."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.models.catalog import ReviewStatus
from scarab.models.classifications import RISK_CLASSIFICATIONS, RiskLevel
from scarab.models.research import ResearchRecord
from scarab.services.catalog import CatalogError, CatalogService
from scarab.services.fileio import ScriptFileService, safe_filename
from scarab.services.templates import create_research_from_template, research_templates
from scarab.ui.components import EmptyState, SectionHeading
from scarab.ui.themes.spacing import spacing
from scarab.ui.themes.tokens import ThemeName

LOGGER = logging.getLogger(__name__)

_DOCUMENT_FIELDS = (
    ("Description", "description"),
    ("Observed behavior", "observed_behavior"),
    ("Defensive observations", "defensive_observations"),
    ("Detection considerations", "detection_considerations"),
    ("Mitigation notes", "mitigation_notes"),
    ("Research restrictions", "research_restrictions"),
)


class ResearchDocumentationEditor(QWidget):
    saved = Signal(str)

    def __init__(
        self,
        catalog: CatalogService,
        file_service: ScriptFileService,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.catalog = catalog
        self.file_service = file_service
        self._record_id: str | None = None
        self._field_editors: dict[str, QPlainTextEdit] = {}
        self.setAccessibleName("Restricted research documentation editor")
        outer = QVBoxLayout(self)
        outer.addWidget(
            QLabel(
                "Documentation only. This workspace has no executable source field and cannot "
                "convert research into a script."
            )
        )
        self.title = QLineEdit()
        self.risk = QComboBox()
        for definition in RISK_CLASSIFICATIONS:
            self.risk.addItem(
                f"Level {int(definition.level)} — {definition.label}",
                int(definition.level),
            )
        self.status = QComboBox()
        for status in (
            ReviewStatus.UNREVIEWED,
            ReviewStatus.PENDING,
            ReviewStatus.REVIEWED,
            ReviewStatus.RESTRICTED,
            ReviewStatus.ARCHIVED,
        ):
            self.status.addItem(status.value.replace("-", " ").title(), status.value)
        self.references = QLineEdit()
        self.references.setPlaceholderText("https://example.org/reference, one per line")
        self.attack_ids = QLineEdit()
        self.attack_ids.setPlaceholderText("T0000 or T0000.001")
        form = QFormLayout()
        form.addRow("Title", self.title)
        form.addRow("Risk classification", self.risk)
        form.addRow("Review status", self.status)
        form.addRow("Public references", self.references)
        form.addRow("MITRE ATT&CK identifiers", self.attack_ids)
        for label, key in _DOCUMENT_FIELDS:
            editor = QPlainTextEdit()
            editor.setAccessibleName(label)
            editor.setMaximumHeight(100)
            self._field_editors[key] = editor
            form.addRow(label, editor)
        outer.addLayout(form, 1)
        buttons = QHBoxLayout()
        self.save_button = QPushButton("Save documentation")
        self.save_button.clicked.connect(self._save)
        self.export_button = QPushButton("Export Markdown / JSON")
        self.export_button.clicked.connect(self._export)
        self.delete_button = QPushButton("Delete research record")
        self.delete_button.clicked.connect(self._delete)
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.export_button)
        buttons.addWidget(self.delete_button)
        outer.addLayout(buttons)
        self.clear()

    def set_record(self, record: ResearchRecord | None) -> None:
        self._record_id = record.id if record else None
        enabled = record is not None
        for widget in (self.title, self.risk, self.status, self.references, self.attack_ids):
            widget.setEnabled(enabled)
        for editor in self._field_editors.values():
            editor.setEnabled(enabled)
        for button in (self.save_button, self.export_button, self.delete_button):
            button.setEnabled(enabled)
        if record is None:
            self.title.clear()
            self.references.clear()
            self.attack_ids.clear()
            for editor in self._field_editors.values():
                editor.clear()
            return
        self.title.setText(record.title)
        self.risk.setCurrentIndex(self.risk.findData(record.risk_level))
        self.status.setCurrentIndex(self.status.findData(record.review_status))
        self.references.setText("\n".join(json.loads(record.reference_urls)))
        self.attack_ids.setText(", ".join(json.loads(record.attack_ids)))
        for _label, key in _DOCUMENT_FIELDS:
            self._field_editors[key].setPlainText(getattr(record, key))

    def clear(self) -> None:
        self.set_record(None)

    def _save(self) -> None:
        if self._record_id is None:
            return
        changes: dict[str, str | int | list[str]] = {
            "title": self.title.text(),
            "risk_level": int(self.risk.currentData()),
            "review_status": str(self.status.currentData()),
            "reference_urls": [
                item.strip() for item in self.references.text().splitlines() if item.strip()
            ],
            "attack_ids": [
                item.strip()
                for item in self.attack_ids.text().replace(",", "\n").splitlines()
                if item.strip()
            ],
        }
        changes.update({key: editor.toPlainText() for key, editor in self._field_editors.items()})
        try:
            self.catalog.update_research_record(self._record_id, **changes)
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            LOGGER.exception("Could not save research documentation %s", self._record_id)
            QMessageBox.warning(self, "Documentation save failed", str(error))
            return
        self.saved.emit(self._record_id)

    def _export(self) -> None:
        if self._record_id is None:
            return
        record = self.catalog.get_research_record(self._record_id)
        if record is None:
            QMessageBox.warning(self, "Export failed", "The selected record no longer exists.")
            return
        choices = ("Markdown", "JSON")
        selected, accepted = QInputDialog.getItem(
            self, "Export research documentation", "Format:", choices, 0, False
        )
        if not accepted:
            return
        suffix = ".md" if selected == "Markdown" else ".json"
        suggested = safe_filename(record.title) + suffix
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export research documentation", suggested, f"{selected} (*{suffix})"
        )
        if not filename:
            return
        path = Path(filename)
        destination = path.with_suffix(suffix)
        overwrite = destination.exists()
        if (
            overwrite
            and QMessageBox.question(
                self, "Overwrite file", f'"{destination.name}" already exists. Replace it?'
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            self.file_service.export_research(
                record, path, format_name=selected.casefold(), overwrite=overwrite
            )
        except (OSError, ValueError, CatalogError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Export failed", str(error))

    def _delete(self) -> None:
        if self._record_id is None:
            return
        if (
            QMessageBox.warning(
                self,
                "Delete research documentation",
                "Permanently delete this documentation-only record?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        identifier = self._record_id
        try:
            self.catalog.delete_research_record(identifier)
        except (CatalogError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Delete failed", str(error))
            return
        self.saved.emit("")


class ResearchVaultPage(QWidget):
    def __init__(
        self,
        catalog: CatalogService,
        file_service: ScriptFileService,
        parent: QWidget | None = None,
        *,
        database: DatabaseManager | None = None,
        settings: SettingsRepository | None = None,
        theme_provider: Callable[[], ThemeName] | None = None,
    ) -> None:
        super().__init__(parent)
        self.catalog = catalog
        self.file_service = file_service
        self.database = database
        self.settings = settings
        self.theme_provider = theme_provider
        self._records: list[ResearchRecord] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*(spacing("spacing-05") for _ in range(4)))
        layout.addWidget(
            SectionHeading(
                "Research Vault",
                "Defensive, documentation-only records. "
                "Executable source and conversion are prohibited.",
            )
        )
        controls = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setAccessibleName("Search research documentation")
        self.search.setPlaceholderText("Search titles, observations, references, and mitigations")
        self.search.textChanged.connect(self.refresh)
        controls.addWidget(self.search, 1)
        create = QPushButton("New documentation record")
        create.clicked.connect(self.new_record)
        controls.addWidget(create)
        self.chronicle_button = QPushButton("Chronicle history")
        self.chronicle_button.setAccessibleName("Open selected research documentation history")
        self.chronicle_button.clicked.connect(self.open_chronicle)
        self.chronicle_button.setVisible(
            database is not None and settings is not None and theme_provider is not None
        )
        controls.addWidget(self.chronicle_button)
        template = QPushButton("New from template")
        template.clicked.connect(self.new_from_template)
        controls.addWidget(template)
        layout.addLayout(controls)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Title", "Classification", "Review status"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setAccessibleName("Documentation-only research records")
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.editor = ResearchDocumentationEditor(catalog, file_service)
        self.editor.saved.connect(self._saved)
        self.splitter.addWidget(self.table)
        self.splitter.addWidget(self.editor)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 2)
        layout.addWidget(self.splitter, 1)
        self.empty_state = EmptyState(
            "No research documentation",
            "Create defensive notes or an authorized lab plan. Records remain non-executable.",
            "locked",
        )
        layout.addWidget(self.empty_state)
        self.refresh()

    def refresh(self, *_: object) -> None:
        selected_id = self.editor._record_id
        self._records = self.catalog.list_research_records(query=self.search.text())
        self.table.setRowCount(len(self._records))
        selected_row = None
        for row, record in enumerate(self._records):
            classification = next(
                (
                    definition.label
                    for definition in RISK_CLASSIFICATIONS
                    if int(definition.level) == record.risk_level
                ),
                "Unknown",
            )
            for column, value in enumerate(
                (
                    record.title,
                    classification,
                    record.review_status.replace("-", " ").title(),
                )
            ):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, record.id)
                self.table.setItem(row, column, item)
            if record.id == selected_id:
                selected_row = row
        has_records = bool(self._records)
        self.table.setVisible(has_records)
        self.editor.setVisible(has_records)
        self.empty_state.setVisible(not has_records)
        self.chronicle_button.setEnabled(selected_row is not None)
        if selected_row is not None:
            self.table.selectRow(selected_row)
            self.editor.set_record(self._records[selected_row])
        elif not has_records:
            self.editor.clear()

    def open_record(self, identifier: str) -> None:
        self.refresh()
        for row, record in enumerate(self._records):
            if record.id == identifier:
                self.table.selectRow(row)
                self.editor.set_record(record)
                return

    def open_chronicle(self) -> None:
        record_id = self.editor._record_id
        if (
            record_id is None
            or self.database is None
            or self.settings is None
            or self.theme_provider is None
        ):
            return
        from scarab.ui.chronicle import ChronicleDialog

        try:
            dialog = ChronicleDialog(
                self.database,
                self.catalog,
                "research",
                record_id,
                self.settings,
                self.theme_provider,
                self,
            )
        except (CatalogError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Chronicle history unavailable", str(error))
            return
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
            self.open_record(record_id)

    def new_record(self) -> None:
        try:
            record = self.catalog.create_research_record(
                title="New defensive research record",
                risk_level=RiskLevel.PURE_MALICE,
                review_status=ReviewStatus.RESTRICTED,
            )
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Could not create research record", str(error))
            return
        self.refresh()
        for row, existing in enumerate(self._records):
            if existing.id == record.id:
                self.table.selectRow(row)
                break

    def new_from_template(self) -> None:
        templates = research_templates()
        selected, accepted = QInputDialog.getItem(
            self,
            "New documentation from template",
            "Choose a documentation template:",
            [item.title for item in templates],
            0,
            False,
        )
        if not accepted:
            return
        template = templates[[item.title for item in templates].index(selected)]
        try:
            record = create_research_from_template(self.catalog, template.identifier)
        except (CatalogError, ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Template creation failed", str(error))
            return
        self.refresh()
        for row, existing in enumerate(self._records):
            if existing.id == record.id:
                self.table.selectRow(row)
                break

    def _selection_changed(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._records):
            self.editor.clear()
            self.chronicle_button.setEnabled(False)
            return
        self.editor.set_record(self._records[row])
        self.chronicle_button.setEnabled(True)

    def _saved(self, identifier: str) -> None:
        self.refresh()
        if not identifier:
            self.editor.clear()
            return
        for row, record in enumerate(self._records):
            if record.id == identifier:
                self.table.selectRow(row)
                break

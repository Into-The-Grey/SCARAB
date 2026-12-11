"""Local inventory and passive hardware-discovery workspace."""

from __future__ import annotations

import codecs
import json
from collections.abc import Callable
from datetime import UTC, datetime

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.exc import SQLAlchemyError

from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.hardware.discovery import SerialPortObservation
from scarab.hardware.models import BoardProfileSpec
from scarab.hardware.profiles import BoardProfileService
from scarab.hardware.serial_receive import ReceiveOnlySerialSession
from scarab.models.hardware import HardwareInventoryRecord
from scarab.services.hardware import HardwareInventoryService
from scarab.ui.components import SectionHeading
from scarab.ui.hardware_runtime import HardwareMonitor, HardwareScanResult
from scarab.ui.themes.spacing import spacing
from scarab.ui.themes.tokens import HARDWARE_STATUS_TOKENS, ThemeName, theme_tokens

_PAGE_SIZE = 100


class _PageControls(QWidget):
    def __init__(self, dataset: str, refresh: Callable[[], None]) -> None:
        super().__init__()
        self.offset = 0
        self._displayed_offset = 0
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.previous = QPushButton("Previous")
        self.previous.setAccessibleName(f"Previous {dataset} page")
        self.previous.clicked.connect(lambda: self._move(-_PAGE_SIZE, refresh))
        layout.addWidget(self.previous)
        self.status = QLabel()
        self.status.setAccessibleName(f"{dataset.capitalize()} page range")
        layout.addWidget(self.status, 1)
        self.next = QPushButton("Next")
        self.next.setAccessibleName(f"Next {dataset} page")
        self.next.clicked.connect(lambda: self._move(_PAGE_SIZE, refresh))
        layout.addWidget(self.next)

    def _move(self, delta: int, refresh: Callable[[], None]) -> None:
        self.offset += delta
        refresh()

    def update_range(self, fetched: int) -> None:
        self._displayed_offset = self.offset
        previous_focused = self.previous.hasFocus()
        next_focused = self.next.hasFocus()
        self.previous.setEnabled(self.offset > 0)
        self.next.setEnabled(fetched > _PAGE_SIZE)
        if previous_focused and not self.previous.isEnabled() and self.next.isEnabled():
            self.next.setFocus()
        elif next_focused and not self.next.isEnabled() and self.previous.isEnabled():
            self.previous.setFocus()
        self.status.setText(
            f"Page {self.offset // _PAGE_SIZE + 1} · "
            f"Rows {self.offset + 1}–{self.offset + min(fetched, _PAGE_SIZE)}"
            if fetched
            else "No results"
        )

    def restore_offset(self) -> None:
        self.offset = self._displayed_offset


class HardwarePage(QWidget):
    def __init__(
        self,
        database: DatabaseManager,
        monitor: HardwareMonitor,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = HardwareInventoryService(database)
        self._profile_service = BoardProfileService(database)
        self._monitor = monitor
        self._theme = ThemeName.GRAY100
        self._records: dict[str, HardwareInventoryRecord] = {}
        self._inspected: HardwareInventoryRecord | None = None
        self._history_selection: str | None = None
        self._inventory_query = ""
        self._history_query = ""
        self._profiles = self._profile_service.list_profiles()
        self._latest_serial_ports: tuple[SerialPortObservation, ...] = ()
        self._selected_serial_ports: dict[str, str] = {}
        self._serial_session = ReceiveOnlySerialSession(self)
        self._serial_decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._serial_error_message: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(*(spacing("spacing-06") for _ in range(4)))
        root.setSpacing(spacing("spacing-05"))
        title = QLabel("Hardware")
        title.setObjectName("pageHeading")
        root.addWidget(title)
        introduction = QLabel(
            "Passively inventory connected USB devices. Discovery does not open serial ports. "
            "Serial output is never transmitted or saved."
        )
        introduction.setObjectName("secondaryText")
        introduction.setWordWrap(True)
        root.addWidget(introduction)

        controls = QHBoxLayout()
        self.scan_button = QPushButton("Scan now")
        self.scan_button.setAccessibleName("Scan for connected hardware")
        self.scan_button.clicked.connect(self._start_scan)
        controls.addWidget(self.scan_button)
        self.stop_button = QPushButton("Cancel scan")
        self.stop_button.setAccessibleName("Cancel hardware scan")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self._monitor.cancel_scan)
        controls.addWidget(self.stop_button)
        self.scan_status = QLabel("Discovery has not run.")
        self.scan_status.setTextFormat(Qt.TextFormat.PlainText)
        self.scan_status.setAccessibleName("Hardware discovery status")
        controls.addWidget(self.scan_status, 1)
        root.addLayout(controls)

        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Hardware inventory and history")
        self.inventory_tab = QWidget()
        self._build_inventory_tab()
        self.history_tab = QWidget()
        self._build_history_tab()
        self.diagnostics_tab = QWidget()
        self._build_diagnostics_tab()
        self.serial_tab = QWidget()
        self._build_serial_tab()
        self.tabs.addTab(self.inventory_tab, "Inventory")
        self.tabs.addTab(self.history_tab, "Connection history")
        self.tabs.addTab(self.diagnostics_tab, "Diagnostics")
        self.tabs.addTab(self.serial_tab, "Receive-only monitor")
        root.addWidget(self.tabs, 1)

        self._monitor.scan_completed.connect(self._scan_completed)
        self._monitor.scan_failed.connect(self._scan_failed)
        self._monitor.scan_cancelled.connect(self._scan_cancelled)
        self._monitor.running_changed.connect(self._scan_running_changed)
        self._serial_session.data_received.connect(self._append_serial_output)
        self._serial_session.session_failed.connect(self._serial_failed)
        self._serial_session.session_finished.connect(self._serial_finished)
        self._serial_session.running_changed.connect(self._serial_running_changed)
        self.refresh_inventory()
        self.refresh_history()

    def _build_inventory_tab(self) -> None:
        layout = QVBoxLayout(self.inventory_tab)
        filters = QHBoxLayout()
        search_label = QLabel("Search")
        self.search = QLineEdit()
        search_label.setBuddy(self.search)
        self.search.setAccessibleName("Search hardware inventory")
        self.search.setPlaceholderText("Search by name, manufacturer, or product")
        self.search.returnPressed.connect(self._apply_inventory_filters)
        filters.addWidget(search_label)
        filters.addWidget(self.search, 2)
        connection_label = QLabel("Connection")
        self.connection_filter = QComboBox()
        connection_label.setBuddy(self.connection_filter)
        self.connection_filter.setAccessibleName("Filter hardware by connection status")
        self.connection_filter.addItem("All devices", None)
        self.connection_filter.addItem("Connected", True)
        self.connection_filter.addItem("Disconnected", False)
        self.connection_filter.currentIndexChanged.connect(self._apply_inventory_filters)
        filters.addWidget(connection_label)
        filters.addWidget(self.connection_filter)
        self.include_archived = QCheckBox("Include archived")
        self.include_archived.toggled.connect(self._apply_inventory_filters)
        filters.addWidget(self.include_archived)
        layout.addLayout(filters)

        self.inventory_sort = QComboBox()
        self.inventory_sort.setAccessibleName("Inventory sort order")
        self.inventory_sort.addItem("Favorites, then name", False)
        self.inventory_sort.addItem("Favorites, then most recently observed", True)
        self.inventory_sort.currentIndexChanged.connect(self._apply_inventory_filters)
        sort_form = QFormLayout()
        sort_form.addRow("Sort inventory", self.inventory_sort)
        layout.addLayout(sort_form)

        self.inventory_table = QTableWidget(0, 5)
        self.inventory_table.setHorizontalHeaderLabels(
            ["Device", "Connection", "Board profile", "Source", "Last observed"]
        )
        self.inventory_table.setAccessibleName("Hardware inventory records")
        self.inventory_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.inventory_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.inventory_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.inventory_table.itemSelectionChanged.connect(self._selection_changed)
        self.inventory_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.inventory_table, 1)
        self.inventory_empty = QLabel()
        self.inventory_empty.setObjectName("secondaryText")
        self.inventory_empty.setWordWrap(True)
        layout.addWidget(self.inventory_empty)
        self.inventory_pages = _PageControls("inventory", self.refresh_inventory)
        layout.addWidget(self.inventory_pages)
        self.inspector_status = QLabel()
        self.inspector_status.setTextFormat(Qt.TextFormat.PlainText)
        self.inspector_status.setWordWrap(True)
        layout.addWidget(self.inspector_status)

        details = QFormLayout()
        self.display_name = QLineEdit()
        self.display_name.setAccessibleName("Selected device display name")
        details.addRow("Display name", self.display_name)
        self.profile = QComboBox()
        self.profile.setAccessibleName("Assign board profile")
        self.profile.addItem("No profile assigned", None)
        for item in self._profiles:
            self.profile.addItem(item.name, item.id)
        details.addRow("Board profile", self.profile)
        self.notes = QPlainTextEdit()
        self.notes.setAccessibleName("Local hardware inventory notes")
        self.notes.setMaximumHeight(70)
        details.addRow("Local notes", self.notes)
        layout.addLayout(details)

        actions = QHBoxLayout()
        self.save_details_button = QPushButton("Save details")
        self.save_details_button.setAccessibleName("Save selected hardware details")
        self.save_details_button.clicked.connect(self._save_details)
        actions.addWidget(self.save_details_button)
        self.favorite_button = QPushButton("Toggle favorite")
        self.favorite_button.clicked.connect(self._toggle_favorite)
        actions.addWidget(self.favorite_button)
        self.archive_button = QPushButton("Archive")
        self.archive_button.clicked.connect(self._toggle_archive)
        actions.addWidget(self.archive_button)
        actions.addStretch(1)
        layout.addLayout(actions)
        actions = QHBoxLayout()
        self.new_name = QLineEdit()
        new_name_label = QLabel("Manual device")
        new_name_label.setBuddy(self.new_name)
        self.new_name.setAccessibleName("New manual inventory device name")
        self.new_name.setPlaceholderText("Add a manual inventory record")
        actions.addWidget(new_name_label)
        actions.addWidget(self.new_name, 1)
        self.add_manual_button = QPushButton("Add")
        self.add_manual_button.clicked.connect(self._create_manual)
        actions.addWidget(self.add_manual_button)
        self.manage_profiles_button = QPushButton("Manage board profiles")
        self.manage_profiles_button.clicked.connect(self._manage_profiles)
        actions.addWidget(self.manage_profiles_button)
        layout.addLayout(actions)

    def _build_history_tab(self) -> None:
        layout = QVBoxLayout(self.history_tab)
        layout.addWidget(
            QLabel(
                "Local connection transitions only. Device identifiers, serial output, and "
                "port names are not shown here."
            )
        )
        filters = QHBoxLayout()
        history_search_label = QLabel("Search")
        self.history_search = QLineEdit()
        history_search_label.setBuddy(self.history_search)
        self.history_search.setAccessibleName("Search hardware connection history")
        self.history_search.setPlaceholderText("Search event type or summary")
        self.history_search.returnPressed.connect(self._apply_history_filters)
        filters.addWidget(history_search_label)
        filters.addWidget(self.history_search, 1)
        history_type_label = QLabel("Event type")
        self.history_type = QComboBox()
        history_type_label.setBuddy(self.history_type)
        self.history_type.setAccessibleName("Filter hardware history by event type")
        self.history_type.addItem("All event types", None)
        for event_type in ("connected", "disconnected", "metadata-changed"):
            self.history_type.addItem(event_type.replace("-", " ").title(), event_type)
        self.history_type.currentIndexChanged.connect(self._apply_history_filters)
        filters.addWidget(history_type_label)
        filters.addWidget(self.history_type)
        layout.addLayout(filters)
        self.history_sort = QComboBox()
        self.history_sort.setAccessibleName("Connection history sort order")
        self.history_sort.addItem("Newest first", True)
        self.history_sort.addItem("Oldest first", False)
        self.history_sort.currentIndexChanged.connect(self._apply_history_filters)
        sort_form = QFormLayout()
        sort_form.addRow("Sort history", self.history_sort)
        layout.addLayout(sort_form)
        self.history_table = QTableWidget(0, 4)
        self.history_table.setHorizontalHeaderLabels(["Time", "Device", "Event", "Summary"])
        self.history_table.setAccessibleName("Hardware connection history")
        self.history_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.history_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.history_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.history_table.itemSelectionChanged.connect(self._remember_history_selection)
        self.history_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.history_table, 1)
        self.history_empty = QLabel("No hardware connection events have been recorded.")
        self.history_empty.setObjectName("secondaryText")
        self.history_empty.setWordWrap(True)
        layout.addWidget(self.history_empty)
        self.history_pages = _PageControls("history", self.refresh_history)
        layout.addWidget(self.history_pages)

    def _build_diagnostics_tab(self) -> None:
        layout = QVBoxLayout(self.diagnostics_tab)
        self.run_diagnostics_button = QPushButton("Check selected device metadata")
        self.run_diagnostics_button.setAccessibleName("Run metadata-only diagnostics")
        self.run_diagnostics_button.clicked.connect(self._run_diagnostics)
        layout.addWidget(self.run_diagnostics_button)
        self.diagnostic_status = QLabel("No diagnostic result.")
        _set_status_role(self.diagnostic_status, "unavailable")
        layout.addWidget(self.diagnostic_status)
        self.diagnostic_result = QPlainTextEdit()
        self.diagnostic_result.setAccessibleName("Metadata diagnostic results")
        self.diagnostic_result.setReadOnly(True)
        self.diagnostic_result.setPlaceholderText(
            "Select an inventory record, then run metadata-only diagnostics."
        )
        layout.addWidget(self.diagnostic_result, 1)

    def _build_serial_tab(self) -> None:
        layout = QVBoxLayout(self.serial_tab)
        warning = QLabel(
            "Receive-only session. Opening a port may cause device or driver side effects, "
            "including a board reset. SCARAB never transmits or saves received bytes."
        )
        warning.setObjectName("secondaryText")
        warning.setWordWrap(True)
        layout.addWidget(warning)
        controls = QHBoxLayout()
        serial_port_label = QLabel("Serial port")
        self.serial_port_selection = QComboBox()
        serial_port_label.setBuddy(self.serial_port_selection)
        self.serial_port_selection.setAccessibleName(
            "Choose an enumerated serial port for the selected device"
        )
        self.serial_port_selection.addItem("Select an enumerated serial port", None)
        self.serial_port_selection.currentIndexChanged.connect(self._serial_port_selected)
        controls.addWidget(serial_port_label)
        controls.addWidget(self.serial_port_selection, 1)
        baud_rate_label = QLabel("Baud rate")
        self.baud_rate = QSpinBox()
        baud_rate_label.setBuddy(self.baud_rate)
        self.baud_rate.setRange(300, 2_000_000)
        self.baud_rate.setValue(9600)
        self.baud_rate.setAccessibleName("Receive-only serial baud rate")
        controls.addWidget(baud_rate_label)
        controls.addWidget(self.baud_rate)
        self.start_receive_button = QPushButton("Start receive-only session")
        self.start_receive_button.setAccessibleName("Start receive-only serial session")
        self.start_receive_button.clicked.connect(self._start_receive_session)
        controls.addWidget(self.start_receive_button)
        self.stop_receive_button = QPushButton("Stop")
        self.stop_receive_button.setAccessibleName("Stop receive-only serial session")
        self.stop_receive_button.setEnabled(False)
        self.stop_receive_button.clicked.connect(self._serial_session.stop)
        controls.addWidget(self.stop_receive_button)
        clear_output = QPushButton("Clear output")
        clear_output.setAccessibleName("Clear temporary serial output")
        clear_output.clicked.connect(self._clear_serial_output)
        controls.addWidget(clear_output)
        layout.addLayout(controls)
        self.serial_status = QLabel("No serial session is active.")
        self.serial_status.setTextFormat(Qt.TextFormat.PlainText)
        self.serial_status.setAccessibleName("Receive-only serial session status")
        _set_status_role(self.serial_status, "unavailable")
        layout.addWidget(self.serial_status)
        self.serial_output = QPlainTextEdit()
        self.serial_output.setAccessibleName("Ephemeral receive-only serial output")
        self.serial_output.setReadOnly(True)
        self.serial_output.setPlaceholderText("Received bytes appear here temporarily.")
        layout.addWidget(self.serial_output, 1)

    def _apply_inventory_filters(self) -> None:
        self._inventory_query = self.search.text()
        self.inventory_pages.offset = 0
        self.refresh_inventory()

    def _apply_history_filters(self) -> None:
        self._history_query = self.history_search.text()
        self.history_pages.offset = 0
        self.refresh_history()

    def refresh_inventory(self) -> None:
        pages = self.inventory_pages
        try:
            while True:
                page = self._service.list_inventory(
                    query=self._inventory_query,
                    connected=self.connection_filter.currentData(),
                    include_archived=self.include_archived.isChecked(),
                    recent_first=self.inventory_sort.currentData(),
                    offset=pages.offset,
                    limit=_PAGE_SIZE + 1,
                )
                if page or not pages.offset:
                    break
                pages.offset -= _PAGE_SIZE
            records = {record.id: record for record in page[:_PAGE_SIZE]}
            if self._inspected is not None:
                identifier = self._inspected.id
                self._inspected = records.get(identifier) or self._service.get_inventory(identifier)
        except (ValueError, SQLAlchemyError) as error:
            self.scan_status.setText(f"Could not load inventory: {error}")
            pages.restore_offset()
            return
        self._records = records
        with QSignalBlocker(self.inventory_table):
            self._render_inventory()
        pages.update_range(len(page))
        if self._inspected is None and self._records:
            self.inventory_table.selectRow(0)
        else:
            self._update_inspector_controls()

    def _render_inventory(self) -> None:
        self.inventory_table.setRowCount(0)
        for row, record in enumerate(self._records.values()):
            self.inventory_table.insertRow(row)
            profile_name = next(
                (
                    profile.name
                    for profile in self._profiles
                    if profile.id == record.assigned_profile_id
                ),
                "Not assigned",
            )
            status = (
                "Connected"
                if record.is_connected
                else "Not observed"
                if record.observation_key is None
                else "Disconnected"
            )
            source = (
                "SIMULATED"
                if record.is_simulated
                else "Observed"
                if record.observation_key is not None
                else "Manual"
            )
            observed = _format_time(record.last_observed_at)
            values = (record.display_name, status, profile_name, source, observed)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, record.id)
                state = (
                    {
                        "Connected": "connected",
                        "Disconnected": "disconnected",
                        "Not observed": "unknown",
                    }[status]
                    if column == 1
                    else "recognized"
                    if column == 2 and record.assigned_profile_id
                    else "simulated"
                    if column == 3 and record.is_simulated
                    else None
                )
                if state:
                    item.setData(Qt.ItemDataRole.UserRole + 1, state)
                    self._apply_item_theme(item, state)
                self.inventory_table.setItem(row, column, item)
            if self._inspected is not None and record.id == self._inspected.id:
                self.inventory_table.selectRow(row)
        self.inventory_table.resizeColumnsToContents()
        self.inventory_empty.setVisible(self.inventory_table.rowCount() == 0)
        if self.inventory_table.rowCount() == 0:
            self.inventory_empty.setText(
                "No matching hardware inventory records."
                if self._inventory_query or self.connection_filter.currentIndex()
                else "No hardware has been inventoried. Scan for devices or add a manual record."
            )

    def apply_theme(self, theme: ThemeName) -> None:
        self._theme = theme
        for row in range(self.inventory_table.rowCount()):
            for column in (1, 2, 3):
                item = self.inventory_table.item(row, column)
                state = item.data(Qt.ItemDataRole.UserRole + 1)
                if isinstance(state, str):
                    self._apply_item_theme(item, state)

    def _apply_item_theme(self, item: QTableWidgetItem, state: str) -> None:
        tokens = theme_tokens(self._theme)
        item.setBackground(QColor(tokens[HARDWARE_STATUS_TOKENS[state]]))
        item.setForeground(QColor(tokens["text-primary"]))

    def refresh_history(self) -> None:
        pages = self.history_pages
        try:
            while True:
                events = self._service.list_connection_events(
                    event_type=self.history_type.currentData(),
                    query=self._history_query,
                    newest_first=self.history_sort.currentData(),
                    offset=pages.offset,
                    limit=_PAGE_SIZE + 1,
                )
                if events or not pages.offset:
                    break
                pages.offset -= _PAGE_SIZE
        except SQLAlchemyError as error:
            self.scan_status.setText(f"Could not load connection history: {error}")
            pages.restore_offset()
            return
        with QSignalBlocker(self.history_table):
            self.history_table.setRowCount(0)
            for row, event in enumerate(events[:_PAGE_SIZE]):
                self.history_table.insertRow(row)
                device = event.inventory_record
                values = (
                    _format_time(event.observed_at),
                    device.display_name if device is not None else "Unknown device",
                    event.event_type.replace("-", " ").title(),
                    f"SIMULATED: {event.summary}" if event.is_simulated else event.summary,
                )
                for column, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setData(Qt.ItemDataRole.UserRole, event.id)
                    self.history_table.setItem(row, column, item)
                if event.id == self._history_selection:
                    self.history_table.selectRow(row)
        self.history_table.resizeColumnsToContents()
        self.history_empty.setText(
            "No matching hardware connection events."
            if self._history_query or self.history_type.currentIndex()
            else "No hardware connection events have been recorded."
        )
        self.history_empty.setVisible(not events)
        pages.update_range(len(events))

    def _remember_history_selection(self) -> None:
        selected = self.history_table.selectedItems()
        if selected:
            self._history_selection = selected[0].data(Qt.ItemDataRole.UserRole)

    def _selected_record(self) -> HardwareInventoryRecord | None:
        return self._inspected

    def _selection_changed(self) -> None:
        selected = self.inventory_table.selectedItems()
        if not selected:
            return
        record = self._records[selected[0].data(Qt.ItemDataRole.UserRole)]
        if self._inspected is None or self._inspected.id != record.id:
            self._inspected = record
            self._load_inspector()
        self._update_inspector_controls()

    def _load_inspector(self) -> None:
        record = self._selected_record()
        self.display_name.setText(record.display_name if record else "")
        self.profile.setCurrentIndex(
            max(0, self.profile.findData(record.assigned_profile_id if record else None))
        )
        self.notes.setPlainText(record.user_notes if record else "")

    def _update_inspector_controls(self) -> None:
        record = self._selected_record()
        if record is None:
            self.inspector_status.setText("Select a device to inspect its details.")
        elif record.id not in self._records:
            self.inspector_status.setText(f"Inspecting {record.display_name} (not on this page)")
        else:
            self.inspector_status.setText(f"Inspecting {record.display_name}")
        enabled = record is not None
        for control in (
            self.display_name,
            self.profile,
            self.notes,
            self.save_details_button,
            self.favorite_button,
            self.archive_button,
            self.run_diagnostics_button,
        ):
            control.setEnabled(enabled)
        self.serial_port_selection.setEnabled(
            bool(record and record.is_connected and not record.is_simulated)
        )
        self._populate_serial_ports(record)
        selected_port = self._selected_serial_port(record)
        available_ports = {port.device for port in self._latest_serial_ports}
        self.start_receive_button.setEnabled(
            bool(
                record
                and record.is_connected
                and not record.is_simulated
                and selected_port in available_ports
            )
            and not self._serial_session.is_running
        )
        self.favorite_button.setText(
            "Remove favorite" if record is not None and record.is_favorite else "Add favorite"
        )
        self.archive_button.setText(
            "Restore from archive" if record is not None and record.is_archived else "Archive"
        )

    def _start_scan(self) -> None:
        self._monitor.refresh()

    def _scan_completed(self, result: HardwareScanResult) -> None:
        label = "Simulated scan complete" if result.snapshot.simulated else "Scan complete"
        self.scan_status.setText(f"{label}: {len(result.snapshot.devices)} device(s) observed.")
        _set_status_role(
            self.scan_status, "simulated" if result.snapshot.simulated else "diagnostic-success"
        )
        self._latest_serial_ports = (
            () if result.snapshot.simulated else result.snapshot.serial_ports
        )
        self.refresh_inventory()
        self.refresh_history()

    def _scan_failed(self, message: str) -> None:
        self._latest_serial_ports = ()
        self._update_inspector_controls()
        self.scan_status.setText(f"Discovery failed: {message}")
        _set_status_role(self.scan_status, "diagnostic-failure")

    def _scan_cancelled(self) -> None:
        self.scan_status.setText("Discovery cancelled.")
        _set_status_role(self.scan_status, "unavailable")

    def _scan_running_changed(self, running: bool) -> None:
        self.scan_button.setEnabled(not running)
        self.stop_button.setEnabled(running)
        if running:
            self.scan_status.setText("Scanning local device metadata…")
            _set_status_role(self.scan_status, "active-observation")

    def _save_details(self) -> None:
        record = self._selected_record()
        if record is None:
            return
        try:
            self._service.save_details(
                record.id,
                self.display_name.text(),
                self.notes.toPlainText(),
                self.profile.currentData(),
            )
            self.refresh_inventory()
            self._load_inspector()
            self._show_success("Hardware inventory details saved.")
        except (ValueError, SQLAlchemyError) as error:
            self._show_error("Could not save hardware details", str(error))

    def _toggle_favorite(self) -> None:
        record = self._selected_record()
        if record is None:
            return
        try:
            self._service.set_favorite(record.id, not record.is_favorite)
            self.refresh_inventory()
        except (ValueError, SQLAlchemyError) as error:
            self._show_error("Could not update favorite", str(error))

    def _toggle_archive(self) -> None:
        record = self._selected_record()
        if record is None:
            return
        try:
            self._service.archive(record.id, archived=not record.is_archived)
            self.refresh_inventory()
        except (ValueError, SQLAlchemyError) as error:
            self._show_error("Could not update archive state", str(error))

    def _create_manual(self) -> None:
        try:
            self._service.create_manual(self.new_name.text())
            self.new_name.clear()
            self.refresh_inventory()
        except (ValueError, SQLAlchemyError) as error:
            self._show_error("Could not add inventory record", str(error))

    def _manage_profiles(self) -> None:
        dialog = BoardProfileDialog(self._profile_service, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._profiles = self._profile_service.list_profiles()
            selected = self.profile.currentData()
            self.profile.clear()
            self.profile.addItem("No profile assigned", None)
            for item in self._profiles:
                self.profile.addItem(item.name, item.id)
            self.profile.setCurrentIndex(max(0, self.profile.findData(selected)))
            self.refresh_inventory()

    def _run_diagnostics(self) -> None:
        record = self._selected_record()
        if record is None:
            return
        try:
            result = self._service.run_metadata_diagnostics(record.id)
            findings = json.loads(result.observation_summary)
            self.diagnostic_status.setText(f"Metadata check: {result.status.title()}")
            _set_status_role(
                self.diagnostic_status,
                "diagnostic-warning" if result.status == "warning" else "diagnostic-success",
            )
            self.diagnostic_result.setPlainText(
                f"Status: {result.status.title()}\n"
                + "\n".join(f"{item['result'].upper()}: {item['summary']}" for item in findings)
                + "\n\nNo device or serial port was opened."
            )
            self.refresh_history()
        except (ValueError, SQLAlchemyError, json.JSONDecodeError) as error:
            self.diagnostic_status.setText("Metadata check failed.")
            _set_status_role(self.diagnostic_status, "diagnostic-failure")
            self._show_error("Metadata diagnostics failed", str(error))

    def _start_receive_session(self) -> None:
        record = self._selected_record()
        port_name = self._selected_serial_port(record)
        if record is None or not record.is_connected or not port_name or record.is_simulated:
            return
        confirmation = QMessageBox.question(
            self,
            "Open receive-only serial port",
            "Opening this port can cause device or driver side effects, including a board reset. "
            "SCARAB will not transmit, and received bytes are held in memory only. Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirmation != QMessageBox.StandardButton.Yes:
            return
        current = self._selected_record()
        if (
            current is None
            or current.id != record.id
            or not current.is_connected
            or current.is_simulated
            or port_name not in {port.device for port in self._latest_serial_ports}
        ):
            self.serial_status.setText("Port availability changed. Scan again before starting.")
            return
        self._clear_serial_output()
        self._serial_error_message = None
        try:
            self._serial_session.start(port_name, self.baud_rate.value())
            self.serial_status.setText("Opening receive-only serial session…")
            _set_status_role(self.serial_status, "active-observation")
        except ValueError as error:
            self._show_error("Could not start receive-only session", str(error))

    def _append_serial_output(self, data: bytes) -> None:
        text = self._serial_decoder.decode(data)
        safe_text = "".join(
            character
            if character.isprintable() or character in "\r\n\t"
            else f"\\x{ord(character):02x}"
            for character in text
        )
        combined = self.serial_output.toPlainText() + safe_text
        self.serial_output.setPlainText(combined[-65_536:])
        cursor = self.serial_output.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.serial_output.setTextCursor(cursor)

    def _serial_failed(self, message: str) -> None:
        self._serial_error_message = message
        self.serial_status.setText(f"Receive-only session failed: {message}")
        _set_status_role(self.serial_status, "diagnostic-failure")

    def _serial_finished(self) -> None:
        if not self._serial_session.is_running and self._serial_error_message is None:
            self.serial_status.setText("Receive-only session stopped.")
            _set_status_role(self.serial_status, "unavailable")

    def _clear_serial_output(self) -> None:
        self.serial_output.clear()
        self._serial_decoder.reset()

    def _serial_running_changed(self, running: bool) -> None:
        self.stop_receive_button.setEnabled(running)
        self._update_inspector_controls()

    def shutdown(self) -> bool:
        return self._serial_session.shutdown()

    def _populate_serial_ports(self, record: HardwareInventoryRecord | None) -> None:
        selected = self._selected_serial_ports.get(record.id) if record is not None else None
        available = {port.device for port in self._latest_serial_ports}
        if selected not in available:
            selected = None
        self.serial_port_selection.blockSignals(True)
        self.serial_port_selection.clear()
        self.serial_port_selection.addItem("Select an enumerated serial port", None)
        for port in self._latest_serial_ports:
            self.serial_port_selection.addItem(
                f"{port.device} — {port.description}",
                port.device,
            )
        index = self.serial_port_selection.findData(selected)
        self.serial_port_selection.setCurrentIndex(max(0, index))
        self.serial_port_selection.blockSignals(False)
        if record is not None and selected is None:
            self._selected_serial_ports.pop(record.id, None)

    def _selected_serial_port(self, record: HardwareInventoryRecord | None) -> str | None:
        if record is None:
            return None
        value = self.serial_port_selection.currentData()
        return value if isinstance(value, str) else None

    def _serial_port_selected(self, _index: int) -> None:
        record = self._selected_record()
        port_name = self._selected_serial_port(record)
        if record is not None and port_name is not None:
            self._selected_serial_ports[record.id] = port_name
        elif record is not None:
            self._selected_serial_ports.pop(record.id, None)
        self._update_inspector_controls()

    def _show_success(self, message: str) -> None:
        self.scan_status.setText(message)

    def _show_error(self, title: str, message: str) -> None:
        dialog = QMessageBox(QMessageBox.Icon.Warning, title, message, parent=self)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.exec()


class HardwareSettings:
    def __init__(
        self,
        settings: SettingsRepository,
        on_change: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        self.widget = QWidget(parent)
        layout = QVBoxLayout(self.widget)
        layout.addWidget(SectionHeading("Hardware discovery"))
        form = QFormLayout()
        self.automatic = QCheckBox("Run passive discovery periodically")
        self.automatic.setAccessibleName("Enable periodic hardware discovery")
        self.automatic.setChecked(settings.get("hardware.automatic_discovery") is True)
        form.addRow("Background discovery", self.automatic)
        self.on_startup = QCheckBox("Discover devices when SCARAB starts")
        self.on_startup.setAccessibleName("Discover hardware on application startup")
        self.on_startup.setChecked(settings.get("hardware.discover_on_startup") is True)
        form.addRow("Startup discovery", self.on_startup)
        self.interval = QSpinBox()
        self.interval.setRange(5, 3600)
        self.interval.setSuffix(" seconds")
        self.interval.setAccessibleName("Hardware discovery interval")
        self.interval.setValue(int(settings.get("hardware.discovery_interval_seconds", 30)))
        form.addRow("Polling interval", self.interval)
        self.persist_history = QCheckBox("Save connection transition history")
        self.persist_history.setAccessibleName("Save hardware connection history")
        self.persist_history.setChecked(
            settings.get("hardware.persist_connection_history", True) is True
        )
        form.addRow("History", self.persist_history)
        self.notifications = QCheckBox("Notify me when the hardware inventory changes")
        self.notifications.setAccessibleName("Enable hardware desktop notifications")
        self.notifications.setChecked(settings.get("hardware.desktop_notifications") is True)
        form.addRow("Notifications", self.notifications)
        layout.addLayout(form)
        privacy = QLabel(
            "Discovery is read-only and does not open serial ports. Serial output is not saved. "
            "Turning off history affects future events only; existing local history is retained."
        )
        privacy.setObjectName("secondaryText")
        privacy.setWordWrap(True)
        layout.addWidget(privacy)
        layout.addStretch(1)
        self._settings = settings
        self._on_change = on_change
        for control in (
            self.automatic,
            self.on_startup,
            self.interval,
            self.persist_history,
            self.notifications,
        ):
            if isinstance(control, QCheckBox):
                control.toggled.connect(self._save)
            else:
                control.valueChanged.connect(self._save)

    def _save(self, *_args: object) -> None:
        self._settings.set("hardware.automatic_discovery", self.automatic.isChecked())
        self._settings.set("hardware.discover_on_startup", self.on_startup.isChecked())
        self._settings.set("hardware.discovery_interval_seconds", self.interval.value())
        self._settings.set("hardware.persist_connection_history", self.persist_history.isChecked())
        self._settings.set("hardware.desktop_notifications", self.notifications.isChecked())
        self._on_change()


class BoardProfileDialog(QDialog):
    def __init__(self, service: BoardProfileService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._service = service
        self._selected_id: str | None = None
        self.setWindowTitle("Manage board profiles")
        self.setMinimumSize(720, 480)
        root = QVBoxLayout(self)
        columns = QHBoxLayout()
        self.profile_list = QListWidget()
        self.profile_list.setAccessibleName("Available board profiles")
        self.profile_list.currentRowChanged.connect(self._load_selected)
        columns.addWidget(self.profile_list, 1)
        form_widget = QWidget()
        form = QFormLayout(form_widget)
        self.name = QLineEdit()
        self.name.setAccessibleName("Board profile name")
        form.addRow("Name", self.name)
        self.family = QLineEdit()
        self.family.setAccessibleName("Board family")
        form.addRow("Family", self.family)
        self.manufacturer = QLineEdit()
        self.manufacturer.setAccessibleName("Board manufacturer")
        form.addRow("Manufacturer", self.manufacturer)
        self.microcontroller = QLineEdit()
        self.microcontroller.setAccessibleName("Board microcontroller")
        form.addRow("Microcontroller", self.microcontroller)
        self.notes = QPlainTextEdit()
        self.notes.setAccessibleName("Board profile notes")
        form.addRow("User notes", self.notes)
        columns.addWidget(form_widget, 2)
        root.addLayout(columns, 1)
        self.status = QLabel(
            "Bundled profiles are read-only. Custom profiles are descriptive and do not compile."
        )
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        buttons = QHBoxLayout()
        self.new_button = QPushButton("New profile")
        self.new_button.clicked.connect(self._new_profile)
        buttons.addWidget(self.new_button)
        self.duplicate_button = QPushButton("Duplicate")
        self.duplicate_button.clicked.connect(self._duplicate_profile)
        buttons.addWidget(self.duplicate_button)
        self.save_button = QPushButton("Save profile")
        self.save_button.clicked.connect(self._save_profile)
        buttons.addWidget(self.save_button)
        self.archive_button = QPushButton("Archive custom profile")
        self.archive_button.clicked.connect(self._archive_profile)
        buttons.addWidget(self.archive_button)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.accept)
        buttons.addWidget(close_button)
        root.addLayout(buttons)
        self._refresh_profiles()

    def _refresh_profiles(self, selected_id: str | None = None) -> None:
        self._profile_records = self._service.list_profiles()
        self.profile_list.clear()
        for record in self._profile_records:
            label = f"{record.name} (bundled, read-only)" if record.is_bundled else record.name
            self.profile_list.addItem(label)
            self.profile_list.item(self.profile_list.count() - 1).setData(
                Qt.ItemDataRole.UserRole, record.id
            )
        if selected_id is not None:
            for row in range(self.profile_list.count()):
                if self.profile_list.item(row).data(Qt.ItemDataRole.UserRole) == selected_id:
                    self.profile_list.setCurrentRow(row)
                    return
        if self.profile_list.count():
            self.profile_list.setCurrentRow(0)
        else:
            self._new_profile()

    def _load_selected(self, row: int) -> None:
        item = self.profile_list.item(row) if row >= 0 else None
        identifier = item.data(Qt.ItemDataRole.UserRole) if item else None
        record = next(
            (profile for profile in self._profile_records if profile.id == identifier),
            None,
        )
        self._selected_id = record.id if record else None
        self.name.setText(record.name if record else "")
        self.family.setText(record.family if record else "")
        self.manufacturer.setText(record.manufacturer or "" if record else "")
        self.microcontroller.setText(record.microcontroller or "" if record else "")
        self.notes.setPlainText(record.user_notes if record else "")
        editable = record is not None and not record.is_bundled
        for field in (self.name, self.family, self.manufacturer, self.microcontroller, self.notes):
            field.setEnabled(editable)
        self.save_button.setEnabled(editable)
        self.archive_button.setEnabled(editable)
        self.duplicate_button.setEnabled(record is not None)
        self.status.setText(
            "Bundled profile: descriptive data is read-only."
            if record and record.is_bundled
            else "Custom profile: edits affect descriptive metadata only."
            if record
            else "Create a descriptive profile; it will not enable compilation or device control."
        )

    def _new_profile(self) -> None:
        self.profile_list.clearSelection()
        self.profile_list.setCurrentRow(-1)
        self._selected_id = None
        for field in (self.name, self.family, self.manufacturer, self.microcontroller, self.notes):
            field.clear()
            field.setEnabled(True)
        self.save_button.setEnabled(True)
        self.archive_button.setEnabled(False)
        self.duplicate_button.setEnabled(False)
        self.status.setText("New custom profile; no hardware identity is automatically assigned.")
        self.name.setFocus()

    def _save_profile(self) -> None:
        try:
            if self._selected_id is None:
                identifier = self._service.create_custom(
                    BoardProfileSpec(
                        id="custom-profile",
                        name=self.name.text(),
                        family=self.family.text(),
                        manufacturer=self.manufacturer.text() or None,
                        microcontroller=self.microcontroller.text() or None,
                        profile_source="user",
                        verification_status="unverified",
                    ),
                    user_notes=self.notes.toPlainText(),
                )
            else:
                self._service.update_custom(
                    self._selected_id,
                    name=self.name.text(),
                    family=self.family.text(),
                    manufacturer=self.manufacturer.text() or None,
                    microcontroller=self.microcontroller.text() or None,
                    user_notes=self.notes.toPlainText(),
                )
                identifier = self._selected_id
            self._refresh_profiles(identifier)
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Could not save board profile", str(error))

    def _duplicate_profile(self) -> None:
        if self._selected_id is None:
            return
        try:
            identifier = self._service.duplicate(self._selected_id)
            self._refresh_profiles(identifier)
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Could not duplicate board profile", str(error))

    def _archive_profile(self) -> None:
        if self._selected_id is None:
            return
        try:
            self._service.archive_custom(self._selected_id)
            self._refresh_profiles()
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Could not archive board profile", str(error))


def _format_time(value: datetime | None) -> str:
    if value is None:
        return "Unknown"
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def _set_status_role(label: QLabel, state: str) -> None:
    label.setProperty("hardwareStatus", state)
    label.style().unpolish(label)
    label.style().polish(label)

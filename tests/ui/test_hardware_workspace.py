from datetime import UTC, datetime, timedelta

from PySide6.QtCore import Qt, QTimer
from sqlalchemy import insert

from scarab.database.repositories import SettingsRepository
from scarab.hardware.discovery import HardwareDiscoveryService, SerialPortObservation
from scarab.hardware.models import DeviceObservation
from scarab.hardware.profiles import BoardProfileService
from scarab.hardware.simulation import SimulatedDiscoveryBackend, SimulatedScan
from scarab.models.hardware import HardwareConnectionEventRecord, HardwareInventoryRecord
from scarab.services.hardware import HardwareInventoryService
from scarab.ui.hardware_runtime import HardwareMonitor
from scarab.ui.hardware_workspace import BoardProfileDialog, HardwarePage, HardwareSettings
from scarab.ui.themes.theme_manager import ThemeManager
from scarab.ui.themes.tokens import ThemeName, theme_tokens


class SimulatedBackend:
    is_simulated = True

    def discover_usb(self):
        return [
            DeviceObservation(
                identity_key="simulation:test-board",
                display_name="Simulated test board",
                manufacturer="Test manufacturer",
                product="Test board",
                serial_port_name="/dev/ttySIM0",
                observed_at=datetime.now(UTC),
                is_simulated=True,
            )
        ]

    def discover_serial_ports(self):
        return []


class PhysicalObservationBackend:
    def discover_usb(self):
        return [
            DeviceObservation(
                identity_key="test:physical-board",
                display_name="Test board",
                observed_at=datetime.now(UTC),
            )
        ]

    def discover_serial_ports(self):
        return [
            SerialPortObservation(
                device="/dev/ttyACM-test",
                description="Test serial adapter",
            )
        ]


def test_hardware_page_scans_and_labels_simulated_inventory(qtbot, database):
    monitor = HardwareMonitor(database, HardwareDiscoveryService(SimulatedBackend()))
    page = HardwarePage(database, monitor)
    qtbot.addWidget(page)
    page.show()
    page.scan_button.setFocus()

    with qtbot.waitSignal(monitor.scan_completed, timeout=3000):
        qtbot.keyClick(page.scan_button, Qt.Key.Key_Space)

    assert page.inventory_table.rowCount() == 1
    assert page.inventory_table.item(0, 0).text() == "Simulated test board"
    assert page.inventory_table.item(0, 3).text() == "SIMULATED"
    assert page.history_table.rowCount() == 1
    assert "/dev/ttySIM0" not in page.history_table.item(0, 3).text()
    assert monitor.shutdown()


def test_receive_only_requires_explicit_selection_of_an_enumerated_port(qtbot, database):
    monitor = HardwareMonitor(database, HardwareDiscoveryService(PhysicalObservationBackend()))
    page = HardwarePage(database, monitor)
    qtbot.addWidget(page)
    page.show()

    with qtbot.waitSignal(monitor.scan_completed, timeout=3000):
        page.scan_button.click()

    assert not page.start_receive_button.isEnabled()
    assert page.serial_port_selection.findData("/dev/ttyACM-test") == 1
    page.serial_port_selection.setCurrentIndex(1)
    assert page.start_receive_button.isEnabled()
    assert monitor.shutdown()


def test_hardware_metadata_diagnostics_are_visible_and_history_is_opt_in(qtbot, database):
    settings = SettingsRepository(database)
    inventory = HardwareInventoryService(database)
    inventory.create_manual("Bench board")
    monitor = HardwareMonitor(database, HardwareDiscoveryService(SimulatedBackend()))
    page = HardwarePage(database, monitor)
    qtbot.addWidget(page)
    page.show()

    page.tabs.setCurrentWidget(page.diagnostics_tab)
    page.run_diagnostics_button.click()

    assert "Status: Warning" in page.diagnostic_result.toPlainText()
    assert "No device or serial port was opened." in page.diagnostic_result.toPlainText()
    assert len(inventory.list_diagnostic_sessions()) == 1

    calls = []
    hardware_settings = HardwareSettings(settings, lambda: calls.append(True))
    qtbot.addWidget(hardware_settings.widget)
    assert not hardware_settings.automatic.isChecked()
    assert not hardware_settings.on_startup.isChecked()
    hardware_settings.persist_history.setChecked(False)
    hardware_settings.notifications.setChecked(True)
    assert settings.get("hardware.persist_connection_history") is False
    assert settings.get("hardware.desktop_notifications") is True
    assert calls
    assert monitor.shutdown()


def test_board_profile_dialog_protects_bundled_profiles_and_creates_custom(qtbot, database):
    dialog = BoardProfileDialog(BoardProfileService(database))
    qtbot.addWidget(dialog)
    dialog.show()

    assert not dialog.name.isEnabled()
    dialog.new_button.click()
    dialog.name.setText("Test custom board")
    dialog.family.setText("Custom family")
    dialog.manufacturer.setText("Local")
    dialog.microcontroller.setText("Unverified")
    dialog.save_button.click()

    profile = next(
        profile
        for profile in BoardProfileService(database).list_profiles()
        if profile.name == "Test custom board"
    )
    assert not profile.is_bundled
    assert profile.verification_status == "unverified"


def test_inventory_pages_keep_filters_order_selection_and_unsaved_inspector(qtbot, database):
    now = datetime.now(UTC)
    with database.session_scope() as session:
        session.execute(
            insert(HardwareInventoryRecord),
            [
                dict(
                    id=f"board-{i}",
                    display_name=f"Bench {i:03}",
                    is_connected=True,
                    last_observed_at=now + timedelta(seconds=i),
                )
                for i in range(606)
            ]
            + [dict(id="other", display_name="Other", is_connected=False)],
        )
    monitor = HardwareMonitor(database, HardwareDiscoveryService(SimulatedBackend()))
    page = HardwarePage(database, monitor)
    qtbot.addWidget(page)
    page.show()
    page.search.setText("Bench")
    qtbot.keyClick(page.search, Qt.Key.Key_Return)
    page.connection_filter.setCurrentIndex(1)
    page.inventory_sort.setCurrentIndex(1)
    page.inventory_table.selectRow(3)
    assert page.display_name.text() == "Bench 602"
    page.notes.setPlainText("Unsaved inspector note")
    page.inventory_pages.next.setFocus()
    for _ in range(6):
        qtbot.keyClick(page.inventory_pages.next, Qt.Key.Key_Space)

    assert page.inventory_table.rowCount() == 6
    assert page.inventory_table.item(5, 0).text() == "Bench 000"
    assert not page.inventory_pages.next.isEnabled()
    assert "not on this page" in page.inspector_status.text()
    assert page.notes.toPlainText() == "Unsaved inspector note"
    assert page.inventory_pages.previous.accessibleName() == "Previous inventory page"
    for _ in range(6):
        page.inventory_pages.previous.click()
    assert page.inventory_table.currentRow() == 3
    assert page.notes.toPlainText() == "Unsaved inspector note"
    assert page.search.text() == "Bench"
    assert page.connection_filter.currentIndex() == page.inventory_sort.currentIndex() == 1


def test_history_pages_find_device_outside_first_inventory_page(qtbot, database):
    now = datetime.now(UTC)
    with database.session_scope() as session:
        session.execute(
            insert(HardwareInventoryRecord),
            [dict(id=f"board-{i}", display_name=f"Board {i:03}") for i in range(501)],
        )
        session.execute(
            insert(HardwareConnectionEventRecord),
            [
                dict(
                    id=f"event-{i}",
                    inventory_id="board-500",
                    event_type="connected",
                    observed_at=now + timedelta(seconds=i),
                    observation_result="observed",
                    summary=f"Bench event {i:03}",
                    is_simulated=True,
                )
                for i in range(101)
            ],
        )
    monitor = HardwareMonitor(database, HardwareDiscoveryService(SimulatedBackend()))
    page = HardwarePage(database, monitor)
    qtbot.addWidget(page)
    page.tabs.setCurrentWidget(page.history_tab)
    page.history_sort.setCurrentIndex(1)
    page.history_type.setCurrentIndex(1)
    page.history_search.setText("Bench event")
    qtbot.keyClick(page.history_search, Qt.Key.Key_Return)
    page.history_table.selectRow(4)

    page.history_pages.next.click()
    assert page.history_table.rowCount() == 1
    assert page.history_table.item(0, 1).text() == "Board 500"
    assert page.history_table.item(0, 3).text() == "SIMULATED: Bench event 100"
    assert not page.history_pages.next.isEnabled()
    page.history_pages.previous.click()
    assert page.history_table.currentRow() == 4
    assert page.history_table.item(0, 3).text() == "SIMULATED: Bench event 000"


def test_workspace_remains_interactive_while_simulated_discovery_is_blocked(qtbot, database, qapp):
    from threading import Event

    started, release = Event(), Event()

    class SlowSimulation(SimulatedDiscoveryBackend):
        def discover_usb(self):
            started.set()
            release.wait(timeout=5)
            return super().discover_usb()

    monitor = HardwareMonitor(
        database, HardwareDiscoveryService(SlowSimulation([SimulatedScan(())]))
    )
    page = HardwarePage(database, monitor)
    qtbot.addWidget(page)
    page.show()
    try:
        page.scan_button.click()
        qtbot.waitUntil(started.is_set)
        ticks = []
        QTimer.singleShot(0, lambda: ticks.append(True))
        qtbot.waitUntil(lambda: bool(ticks))
        with qtbot.waitSignal(monitor.scan_cancelled, timeout=3000):
            qtbot.keyClick(page.stop_button, Qt.Key.Key_Space)
            assert monitor.is_running and not release.is_set()
            release.set()
        assert page.scan_status.text() == "Discovery cancelled."
    finally:
        release.set()
        assert monitor.shutdown()
    qapp.processEvents()
    assert not monitor.is_running


def test_hardware_status_colors_update_without_rebuilding_workspace(qtbot, database, qapp):
    monitor = HardwareMonitor(database, HardwareDiscoveryService(SimulatedBackend()))
    page = HardwarePage(database, monitor)
    qtbot.addWidget(page)
    with qtbot.waitSignal(monitor.scan_completed):
        page.scan_button.click()
    manager = ThemeManager()
    manager.theme_changed.connect(lambda value: page.apply_theme(ThemeName(value)))
    link = page.inventory_table.item(0, 1)
    source = page.inventory_table.item(0, 3)
    for theme in (ThemeName.WHITE, ThemeName.GRAY10, ThemeName.GRAY90, ThemeName.GRAY100):
        manager.apply(theme, qapp)
        assert link.background().color().name() == theme_tokens(theme)["integrity-success"]
        assert source.background().color().name() == theme_tokens(theme)["historical-snapshot"]
        assert source.text() == "SIMULATED"
    assert monitor.shutdown()

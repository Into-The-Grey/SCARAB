from datetime import UTC, datetime
from threading import Event

import pytest

from scarab.hardware.discovery import HardwareDiscoveryService
from scarab.hardware.exceptions import HardwareDiscoveryError
from scarab.hardware.models import DeviceObservation
from scarab.ui.hardware_runtime import HardwareMonitor, HardwareScanResult


class FakeBackend:
    is_simulated = True

    def __init__(
        self,
        *,
        started: Event | None = None,
        release: Event | None = None,
        error: Exception | None = None,
    ) -> None:
        self.started = started
        self.release = release
        self.error = error

    def discover_usb(self):
        if self.started is not None:
            self.started.set()
        if self.release is not None:
            self.release.wait(timeout=5)
        if self.error is not None:
            raise self.error
        return [
            DeviceObservation(
                identity_key="simulation:test-device",
                display_name="Test board",
                observed_at=datetime.now(UTC),
                is_simulated=True,
            )
        ]

    def discover_serial_ports(self):
        return []


def test_monitor_scans_and_persists_inventory_off_ui_thread(qtbot, database):
    monitor = HardwareMonitor(database, HardwareDiscoveryService(FakeBackend()))

    with qtbot.waitSignal(monitor.scan_completed, timeout=3000) as completed:
        assert monitor.refresh()

    result = completed.args[0]
    assert isinstance(result, HardwareScanResult)
    assert result.snapshot.simulated
    assert len(result.changed_inventory_ids) == 1
    assert not monitor.is_running
    assert monitor.shutdown()


def test_monitor_prevents_overlapping_scans_and_cancels_at_checkpoint(qtbot, database):
    started, release = Event(), Event()
    monitor = HardwareMonitor(
        database,
        HardwareDiscoveryService(FakeBackend(started=started, release=release)),
    )
    assert monitor.refresh()
    qtbot.waitUntil(started.is_set, timeout=3000)
    assert not monitor.refresh()
    with qtbot.waitSignal(monitor.scan_cancelled, timeout=3000):
        monitor.stop()
        release.set()
    qtbot.waitUntil(lambda: not monitor.is_running, timeout=3000)
    assert monitor.shutdown()


def test_monitor_surfaces_discovery_errors_and_validates_polling_interval(qtbot, database):
    monitor = HardwareMonitor(
        database,
        HardwareDiscoveryService(
            FakeBackend(error=HardwareDiscoveryError("Synthetic discovery error"))
        ),
    )
    with pytest.raises(ValueError, match="interval"):
        monitor.start(automatic=True, interval_seconds=1, discover_on_startup=False)
    with qtbot.waitSignal(monitor.scan_failed, timeout=3000) as failed:
        assert monitor.refresh()
    assert failed.args == ["Synthetic discovery error"]
    assert monitor.shutdown()


def test_monitor_polling_is_opt_in_and_does_not_scan_immediately(database):
    started = Event()
    monitor = HardwareMonitor(
        database,
        HardwareDiscoveryService(FakeBackend(started=started)),
    )

    monitor.start(automatic=True, interval_seconds=3600, discover_on_startup=False)
    assert monitor.is_polling
    assert not started.is_set()
    monitor.start(automatic=False, interval_seconds=3600, discover_on_startup=False)

    assert not monitor.is_polling
    assert monitor.shutdown()


def test_cancelling_a_scan_keeps_opted_in_polling_enabled(qtbot, database):
    started, release = Event(), Event()
    monitor = HardwareMonitor(
        database,
        HardwareDiscoveryService(FakeBackend(started=started, release=release)),
    )
    monitor.start(automatic=True, interval_seconds=3600, discover_on_startup=False)
    assert monitor.refresh()
    qtbot.waitUntil(started.is_set, timeout=3000)

    with qtbot.waitSignal(monitor.scan_cancelled, timeout=3000):
        monitor.cancel_scan()
        release.set()

    assert monitor.is_polling
    assert monitor.shutdown()

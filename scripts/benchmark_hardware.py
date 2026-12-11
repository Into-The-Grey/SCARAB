"""Reproduce the INTERFACE synthetic audit; never query or open real devices."""

import os
import platform
import sqlite3
import tracemalloc
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Event, Timer
from time import perf_counter, sleep
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QSettings, QTimer, qVersion
from PySide6.QtWidgets import QApplication
from sqlalchemy import insert

from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.hardware.discovery import HardwareDiscoveryService
from scarab.hardware.models import DeviceObservation
from scarab.hardware.serial_receive import _MAX_CHUNK_BYTES, _MAX_QUEUED_CHUNKS, _SerialReader
from scarab.hardware.simulation import SimulatedDiscoveryBackend, SimulatedScan
from scarab.models.hardware import HardwareConnectionEventRecord, HardwareInventoryRecord
from scarab.services.hardware import HardwareInventoryService
from scarab.ui.hardware_runtime import HardwareMonitor
from scarab.ui.hardware_workspace import HardwarePage
from scarab.ui.main_window import MainWindow
from scarab.ui.themes.theme_manager import ThemeManager
from scarab.ui.themes.tokens import ThemeName
from scarab.ui.themes.typography import register_fonts


def measure(
    label: str, action: Callable[[], object], *, before: Callable[[], None] | None = None
) -> None:
    action()
    samples = []
    for _ in range(5):
        if before is not None:
            before()
        start = perf_counter()
        action()
        samples.append(1000 * (perf_counter() - start))
    print(f"{label}: {median(samples):.3f} ms (max {max(samples):.3f})")


def wait_for_signal(loop: QEventLoop) -> None:
    watchdog = QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(loop.quit)
    watchdog.start(3_000)
    loop.exec()
    assert watchdog.isActive(), "Timed out waiting for the synthetic worker."
    watchdog.stop()


def discovery(size: int, prefix: str = "bench") -> HardwareDiscoveryService:
    now = datetime.now(UTC)
    devices = tuple(
        DeviceObservation(
            identity_key=f"simulation:{prefix}:{i}",
            display_name=f"Simulated board {i}",
            observed_at=now,
            is_simulated=True,
        )
        for i in range(size)
    )
    return HardwareDiscoveryService(SimulatedDiscoveryBackend([SimulatedScan(devices)]))


def seed(database: DatabaseManager, devices: int, events: int) -> None:
    now = datetime.now(UTC)
    with database.session_scope() as session:
        session.execute(
            insert(HardwareInventoryRecord),
            [
                dict(
                    id=f"board-{i}",
                    display_name=f"Board {i:04}",
                    is_connected=i % 2 == 0,
                    manufacturer="Bench maker" if i % 5 == 0 else "Other maker",
                )
                for i in range(devices)
            ],
        )
        if events:
            session.execute(
                insert(HardwareConnectionEventRecord),
                [
                    dict(
                        id=f"event-{i}",
                        inventory_id=f"board-{i % devices}",
                        event_type="connected",
                        observed_at=now + timedelta(seconds=i),
                        observation_result="observed",
                        summary=f"Event {i}",
                        is_simulated=True,
                    )
                    for i in range(events)
                ],
            )


def inventory_workload(db: DatabaseManager, app: QApplication, size: int, events: int) -> None:
    service = HardwareInventoryService(db)
    monitor = HardwareMonitor(db, discovery(0))
    seed(db, size, events)

    def page_load() -> None:
        page = service.list_inventory(limit=101)
        assert len(page) == min(size, 101)

    def filter_devices() -> None:
        page = service.list_inventory(query="Bench maker", connected=True, limit=101)
        assert len(page) == size // 10

    def lookup() -> None:
        assert service.get_inventory(f"board-{size - 1}").display_name == f"Board {size - 1:04}"

    def construct() -> None:
        page = HardwarePage(db, monitor)
        app.processEvents()
        assert page.inventory_table.rowCount() == 100
        page.deleteLater()

    measure(f"Inventory {size} first page", page_load)
    measure(f"Inventory {size} filter", filter_devices)
    measure(f"Inventory {size} indexed lookup", lookup)
    measure(f"Workspace {size} inventory / {events} history", construct)
    page = HardwarePage(db, monitor)
    measure(f"Inventory {size} offscreen table refresh", page.refresh_inventory)
    if events:

        def last_page() -> None:
            rows = service.list_connection_events(offset=events - 100, limit=101)
            assert len(rows) == 100 and rows[-1].id == "event-0"

        measure(f"History {events} last page query", last_page)
        page.history_pages.offset = events - 100
        measure(f"History {events} last page query + table", page.refresh_history)
        assert page.history_table.rowCount() == 100
    if size == 1000:
        manager = ThemeManager()
        manager.theme_changed.connect(lambda value: page.apply_theme(ThemeName(value)))
        page.show()
        app.processEvents()
        for theme in (ThemeName.WHITE, ThemeName.GRAY10, ThemeName.GRAY90, ThemeName.GRAY100):

            def switch(theme: ThemeName = theme) -> None:
                manager.apply(theme, app)
                app.processEvents()
                assert page._theme is theme

            other = ThemeName.WHITE if theme is ThemeName.GRAY100 else ThemeName.GRAY100
            measure(f"Live theme {theme.value}", switch, before=partial(switch, other))
        bounded_buffers(page)
    page.close()
    assert monitor.shutdown()


def bounded_buffers(page: HardwarePage) -> None:
    worker = _SerialReader("synthetic-not-opened", 9600, Event())
    tracemalloc.start()
    for index in range(_MAX_QUEUED_CHUNKS):
        worker._enqueue(bytes([index]) * _MAX_CHUNK_BYTES)
    _, peak = tracemalloc.get_traced_memory()
    print(f"Worker queue full: Python peak {peak / 1024:.1f} KiB")
    tracemalloc.stop()
    assert len(worker.drain()) == _MAX_CHUNK_BYTES * _MAX_QUEUED_CHUNKS
    tracemalloc.start()
    for _ in range(64):
        page._append_serial_output(b"\x00" * 4096)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert len(page.serial_output.toPlainText()) == 65_536
    print(f"Viewer (64 malformed/control chunks): Python peak {peak / 1024:.1f} KiB")


def worker_workload(db: DatabaseManager, app: QApplication, path: Path) -> None:
    class DelayedSimulation(SimulatedDiscoveryBackend):
        def discover_usb(self) -> list[DeviceObservation]:
            sleep(0.1)
            return super().discover_usb()

    monitor = HardwareMonitor(db, HardwareDiscoveryService(DelayedSimulation([SimulatedScan(())])))
    loop = QEventLoop()
    ticks: list[float] = []
    heartbeat = QTimer()
    heartbeat.setInterval(5)
    heartbeat.timeout.connect(lambda: ticks.append(perf_counter()))
    monitor.running_changed.connect(lambda running: None if running else loop.quit())

    def run_scan() -> None:
        ticks.clear()
        heartbeat.start()
        assert monitor.refresh()
        wait_for_signal(loop)
        heartbeat.stop()
        assert len(ticks) >= 5

    measure("Delayed 100 ms simulated Qt scan", run_scan)
    print(f"Heartbeat ticks in final trial: {len(ticks)}")
    assert monitor.shutdown()

    class BlockingSimulation(SimulatedDiscoveryBackend):
        def __init__(self) -> None:
            super().__init__([SimulatedScan(())])
            self.started = Event()
            self.release = Event()

        def discover_usb(self) -> list[DeviceObservation]:
            self.started.set()
            if not self.release.wait(timeout=2):
                raise TimeoutError("Synthetic release missing.")
            return super().discover_usb()

    cancel_times: list[float] = []

    def cancel() -> None:
        backend = BlockingSimulation()
        worker = HardwareMonitor(db, HardwareDiscoveryService(backend))
        cancelled = QEventLoop()
        worker.scan_cancelled.connect(cancelled.quit)
        assert worker.refresh() and backend.started.wait(1)
        start = perf_counter()
        worker.cancel_scan()
        backend.release.set()
        wait_for_signal(cancelled)
        assert worker.shutdown()
        cancel_times.append(1000 * (perf_counter() - start))

    def close_window() -> None:
        backend = BlockingSimulation()
        with patch(
            "scarab.ui.main_window.default_discovery_service",
            return_value=HardwareDiscoveryService(backend),
        ):
            window = MainWindow(
                db,
                SettingsRepository(db),
                ThemeManager(),
                lambda _theme: None,
                QSettings(str(path / "geometry.ini"), QSettings.Format.IniFormat),
            )
        window.show()
        app.processEvents()
        assert window.hardware_monitor.refresh() and backend.started.wait(1)
        releaser = Timer(0.025, backend.release.set)
        releaser.start()
        close_start = perf_counter()
        assert window.close()
        close_times.append(1000 * (perf_counter() - close_start))
        releaser.join()
        app.processEvents()
        assert not window.hardware_monitor.is_running
        window.deleteLater()

    measure("Worker setup + start + cancel + join", cancel)
    print(
        f"Cancel request to joined worker: {median(cancel_times[1:]):.3f} ms "
        f"(max {max(cancel_times[1:]):.3f})"
    )
    close_times: list[float] = []
    for _ in range(6):
        close_window()
    print(
        f"MainWindow close with active scan / 25 ms release: {median(close_times[1:]):.3f} ms "
        f"(max {max(close_times[1:]):.3f})"
    )


def main() -> None:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication([])
    register_fonts()
    print(platform.platform(), platform.python_version(), sqlite3.sqlite_version, qVersion())
    with TemporaryDirectory() as temporary:
        root = Path(temporary)
        for size, events in ((100, 0), (500, 10_000), (1000, 50_000)):
            db = DatabaseManager(root / f"inventory-{size}.sqlite3")
            db.initialize()
            inventory_workload(db, app, size, events)
            db.close()
        db = DatabaseManager(root / "worker.sqlite3")
        db.initialize()
        service = HardwareInventoryService(db)
        trial = 0
        for size in (1, 10, 100):
            measure(f"Discovery snapshot {size} devices", discovery(size).discover)

            def insert_events(size: int = size) -> None:
                nonlocal trial
                trial += 1
                observed = discovery(size, str(trial)).discover()
                # The database grows and reconciles the previous batch during each trial.
                changed = service.observe(observed)
                assert len(changed) >= size

            measure(f"Discovery + persist {size} new devices and transitions", insert_events)
        worker_workload(db, app, root)
        db.close()


if __name__ == "__main__":
    main()

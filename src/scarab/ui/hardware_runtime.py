"""Cancellable background hardware scans and Qt-thread-safe monitor signals."""

from __future__ import annotations

from dataclasses import dataclass
from threading import Event

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot
from sqlalchemy.exc import SQLAlchemyError

from scarab.database.manager import DatabaseManager
from scarab.hardware.discovery import DiscoverySnapshot, HardwareDiscoveryService
from scarab.hardware.exceptions import HardwareError, HardwareOperationCancelled
from scarab.services.hardware import HardwareInventoryService


@dataclass(frozen=True, slots=True)
class HardwareScanResult:
    snapshot: DiscoverySnapshot
    changed_inventory_ids: tuple[str, ...]


class _HardwareScanSignals(QObject):
    completed = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    finished = Signal()


class _HardwareScanWorker(QRunnable):
    def __init__(
        self,
        discovery: HardwareDiscoveryService,
        inventory: HardwareInventoryService,
        cancel_event: Event,
        persist_connection_history: bool,
    ) -> None:
        super().__init__()
        self.discovery = discovery
        self.inventory = inventory
        self.cancel_event = cancel_event
        self.persist_connection_history = persist_connection_history
        self.signals = _HardwareScanSignals()

    def run(self) -> None:
        try:
            snapshot = self.discovery.discover(self.cancel_event)
            changed_ids = self.inventory.observe(
                snapshot,
                persist_connection_history=self.persist_connection_history,
                cancel_event=self.cancel_event,
            )
            self.signals.completed.emit(HardwareScanResult(snapshot, tuple(changed_ids)))
        except HardwareOperationCancelled:
            self.signals.cancelled.emit()
        except (HardwareError, SQLAlchemyError, OSError, ValueError) as error:
            self.signals.failed.emit(str(error))
        finally:
            self.signals.finished.emit()


class HardwareMonitor(QObject):
    """Runs at most one passive discovery/update operation at a time."""

    scan_completed = Signal(object)
    scan_failed = Signal(str)
    scan_cancelled = Signal()
    running_changed = Signal(bool)

    def __init__(
        self,
        database: DatabaseManager,
        discovery: HardwareDiscoveryService,
        *,
        persist_connection_history: bool = True,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._database = database
        self._discovery = discovery
        self._persist_connection_history = persist_connection_history
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._worker: _HardwareScanWorker | None = None
        self._cancel_event: Event | None = None

    @property
    def is_running(self) -> bool:
        return self._worker is not None

    @property
    def is_polling(self) -> bool:
        return self._timer.isActive()

    def set_persist_connection_history(self, enabled: bool) -> None:
        self._persist_connection_history = enabled

    def start(
        self,
        *,
        automatic: bool,
        interval_seconds: int,
        discover_on_startup: bool,
    ) -> None:
        if not 5 <= interval_seconds <= 3600:
            raise ValueError("Discovery interval must be between 5 and 3,600 seconds.")
        if self._timer.isActive():
            self._timer.stop()
        if automatic:
            self._timer.start(interval_seconds * 1000)
        if discover_on_startup:
            self.refresh()

    def refresh(self) -> bool:
        if self._worker is not None:
            return False
        cancel_event = Event()
        worker = _HardwareScanWorker(
            self._discovery,
            HardwareInventoryService(self._database),
            cancel_event,
            self._persist_connection_history,
        )
        self._worker = worker
        self._cancel_event = cancel_event
        worker.signals.completed.connect(self._completed)
        worker.signals.failed.connect(self._failed)
        worker.signals.cancelled.connect(self._cancelled)
        worker.signals.finished.connect(self._finished)
        self.running_changed.emit(True)
        self._pool.start(worker)
        return True

    def stop(self) -> None:
        self._timer.stop()
        self.cancel_scan()

    def cancel_scan(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()

    def shutdown(self, timeout_ms: int = 15_000) -> bool:
        self.stop()
        return self._pool.waitForDone(timeout_ms)

    @Slot(object)
    def _completed(self, result: HardwareScanResult) -> None:
        self.scan_completed.emit(result)

    @Slot(str)
    def _failed(self, message: str) -> None:
        self.scan_failed.emit(message)

    @Slot()
    def _cancelled(self) -> None:
        self.scan_cancelled.emit()

    @Slot()
    def _finished(self) -> None:
        self._worker = None
        self._cancel_event = None
        self.running_changed.emit(False)

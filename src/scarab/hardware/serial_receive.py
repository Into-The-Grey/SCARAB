"""Explicit, receive-only serial observation with a bounded in-memory buffer."""

from __future__ import annotations

from queue import Empty, Full, Queue
from threading import Event, Lock

import serial
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

from scarab.hardware.exceptions import HardwareError

_MAX_CHUNK_BYTES = 4096
_MAX_QUEUED_CHUNKS = 64


class _SerialSignals(QObject):
    data_available = Signal()
    failed = Signal(str)
    finished = Signal()


class _SerialReader(QRunnable):
    def __init__(self, port_name: str, baud_rate: int, cancel_event: Event) -> None:
        super().__init__()
        self.port_name = port_name
        self.baud_rate = baud_rate
        self.cancel_event = cancel_event
        self.signals = _SerialSignals()
        self._chunks: Queue[bytes] = Queue(maxsize=_MAX_QUEUED_CHUNKS)
        self._lock = Lock()
        self._notification_pending = False

    def run(self) -> None:
        try:
            if self.cancel_event.is_set():
                return
            connection = serial.Serial(port=None, baudrate=self.baud_rate, timeout=0.25)
            try:
                connection.dtr = False
                connection.rts = False
                connection.port = self.port_name
                if self.cancel_event.is_set():
                    return
                connection.open()
                while not self.cancel_event.is_set():
                    count = min(max(connection.in_waiting, 1), _MAX_CHUNK_BYTES)
                    chunk = connection.read(count)
                    if chunk:
                        self._enqueue(chunk)
            finally:
                connection.close()
        except (HardwareError, serial.SerialException, OSError, ValueError) as error:
            self.signals.failed.emit(str(error))
        finally:
            self.signals.finished.emit()

    def _enqueue(self, chunk: bytes) -> None:
        with self._lock:
            try:
                self._chunks.put_nowait(chunk)
            except Full as error:
                raise HardwareError("The bounded serial observation buffer is full.") from error
            if not self._notification_pending:
                self._notification_pending = True
                self.signals.data_available.emit()

    def drain(self) -> bytes:
        with self._lock:
            chunks: list[bytes] = []
            while True:
                try:
                    chunks.append(self._chunks.get_nowait())
                except Empty:
                    break
            self._notification_pending = False
        return b"".join(chunks)


class ReceiveOnlySerialSession(QObject):
    """Opens a user-selected serial port for input only and never persists received bytes."""

    data_received = Signal(bytes)
    session_failed = Signal(str)
    session_finished = Signal()
    running_changed = Signal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._worker: _SerialReader | None = None
        self._cancel_event: Event | None = None

    @property
    def is_running(self) -> bool:
        return self._worker is not None

    def start(self, port_name: str, baud_rate: int) -> bool:
        port_name = port_name.strip()
        if not port_name or len(port_name) > 240:
            raise ValueError("Select a valid serial port.")
        if not 300 <= baud_rate <= 2_000_000:
            raise ValueError("Baud rate must be between 300 and 2,000,000.")
        if self._worker is not None:
            return False
        cancel_event = Event()
        worker = _SerialReader(port_name, baud_rate, cancel_event)
        worker.signals.data_available.connect(self._forward_data)
        worker.signals.failed.connect(self._forward_failure)
        worker.signals.finished.connect(self._finished)
        self._worker = worker
        self._cancel_event = cancel_event
        self.running_changed.emit(True)
        self._pool.start(worker)
        return True

    def stop(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()

    def shutdown(self, timeout_ms: int = 2_000) -> bool:
        self.stop()
        return self._pool.waitForDone(timeout_ms)

    @Slot()
    def _finished(self) -> None:
        self._worker = None
        self._cancel_event = None
        self.session_finished.emit()
        self.running_changed.emit(False)

    @Slot()
    def _forward_data(self) -> None:
        worker = self._worker
        chunk = worker.drain() if worker is not None else b""
        if chunk:
            self.data_received.emit(chunk)

    @Slot(str)
    def _forward_failure(self, message: str) -> None:
        self.session_failed.emit(message)

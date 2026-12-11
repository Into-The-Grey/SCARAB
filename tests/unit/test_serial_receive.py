import time
from threading import Event

import pytest

from scarab.hardware import serial_receive
from scarab.hardware.serial_receive import ReceiveOnlySerialSession


class FakeSerial:
    instances = []

    def __init__(self, *, port, baudrate, timeout):
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.dtr = True
        self.rts = True
        self.opened = False
        self.closed = False
        self._data = b"\x00hello"
        self.instances.append(self)

    @property
    def in_waiting(self):
        return len(self._data)

    def open(self):
        self.opened = True

    def read(self, size):
        if self._data:
            data, self._data = self._data[:size], self._data[size:]
            return data
        time.sleep(self.timeout)
        return b""

    def close(self):
        self.closed = True

    def write(self, _data):
        raise AssertionError("Receive-only serial sessions must never write.")


def test_serial_session_receives_only_and_closes_port(monkeypatch, qtbot):
    FakeSerial.instances.clear()
    monkeypatch.setattr(serial_receive.serial, "Serial", FakeSerial)
    session = ReceiveOnlySerialSession()
    captured = bytearray()
    session.data_received.connect(captured.extend)

    assert session.start("/dev/test-port", 9600)
    qtbot.waitUntil(lambda: captured == b"\x00hello", timeout=3000)
    with qtbot.waitSignal(session.session_finished, timeout=3000):
        session.stop()

    assert FakeSerial.instances[0].opened
    assert FakeSerial.instances[0].closed
    assert FakeSerial.instances[0].dtr is False
    assert FakeSerial.instances[0].rts is False
    assert session.shutdown()


def test_serial_session_rejects_invalid_port_and_baud(qtbot):
    session = ReceiveOnlySerialSession()

    with pytest.raises(ValueError, match="serial port"):
        session.start(" ", 9600)
    with pytest.raises(ValueError, match="Baud rate"):
        session.start("/dev/test-port", 0)
    assert session.shutdown()


def test_serial_open_failure_is_reported(qtbot, monkeypatch):
    class DeniedSerial(FakeSerial):
        def open(self):
            raise serial_receive.serial.SerialException("port access denied")

    monkeypatch.setattr(serial_receive.serial, "Serial", DeniedSerial)
    session = ReceiveOnlySerialSession()

    with qtbot.waitSignal(session.session_failed, timeout=3000) as failure:
        assert session.start("/dev/denied", 9600)

    assert failure.args == ["port access denied"]
    qtbot.waitUntil(lambda: not session.is_running, timeout=3000)
    assert session.shutdown()


def test_cancelled_worker_does_not_construct_or_open_serial(monkeypatch, qtbot):
    def forbidden(*_args, **_kwargs):
        pytest.fail("A cancelled worker must not attempt to open a port.")

    monkeypatch.setattr(serial_receive.serial, "Serial", forbidden)
    cancel = Event()
    cancel.set()
    worker = serial_receive._SerialReader("never-opened", 9600, cancel)
    with qtbot.waitSignal(worker.signals.finished):
        worker.run()

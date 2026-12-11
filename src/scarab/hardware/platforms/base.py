"""Shared platform discovery helpers."""

from __future__ import annotations

from typing import Protocol

from scarab.hardware.discovery import SerialPortObservation
from scarab.hardware.models import DeviceObservation


class SerialDiscovery(Protocol):
    def discover(self) -> list[SerialPortObservation]: ...


class PlatformDiscoveryBackend:
    def __init__(self, serial: SerialDiscovery) -> None:
        self._serial = serial

    def discover_serial_ports(self) -> list[SerialPortObservation]:
        return self._serial.discover()

    def discover_usb(self) -> list[DeviceObservation]:
        raise NotImplementedError

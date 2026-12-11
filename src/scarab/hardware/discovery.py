"""Dependency-injected discovery orchestration with passive serial enumeration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Event
from typing import Protocol

from serial.tools import list_ports

from scarab.hardware.exceptions import HardwareOperationCancelled
from scarab.hardware.models import DeviceObservation


@dataclass(frozen=True, slots=True)
class SerialPortObservation:
    device: str
    description: str
    manufacturer: str | None = None
    product: str | None = None
    vendor_id: int | None = None
    product_id: int | None = None
    location: str | None = None


@dataclass(frozen=True, slots=True)
class DiscoverySnapshot:
    devices: tuple[DeviceObservation, ...]
    serial_ports: tuple[SerialPortObservation, ...]
    observed_at: datetime
    simulated: bool = False


class PlatformDiscovery(Protocol):
    def discover_usb(self) -> list[DeviceObservation]: ...

    def discover_serial_ports(self) -> list[SerialPortObservation]: ...


class SerialPortEnumerator:
    """Enumerates OS-reported ports without opening them or retaining serial numbers."""

    def discover(self) -> list[SerialPortObservation]:
        observations = []
        for port in list_ports.comports(include_links=False):
            observations.append(
                SerialPortObservation(
                    device=port.device,
                    description=_safe_text(port.description) or "No description",
                    manufacturer=_safe_text(port.manufacturer),
                    product=_safe_text(port.product),
                    vendor_id=port.vid,
                    product_id=port.pid,
                    location=_safe_text(port.location),
                )
            )
        return observations


class HardwareDiscoveryService:
    def __init__(self, backend: PlatformDiscovery) -> None:
        self._backend = backend

    def discover(self, cancel_event: Event | None = None) -> DiscoverySnapshot:
        _check_cancelled(cancel_event)
        observed_at = datetime.now(UTC)
        devices = self._backend.discover_usb()
        _check_cancelled(cancel_event)
        ports = self._backend.discover_serial_ports()
        _check_cancelled(cancel_event)
        return DiscoverySnapshot(
            devices=tuple(devices),
            serial_ports=tuple(ports),
            observed_at=observed_at,
            simulated=bool(getattr(self._backend, "is_simulated", False)),
        )


def _safe_text(value: str | None, limit: int = 240) -> str | None:
    if value is None:
        return None
    clean = value.replace("\x00", "").strip()
    return clean[:limit] or None


def _check_cancelled(cancel_event: Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise HardwareOperationCancelled("Hardware discovery was cancelled.")

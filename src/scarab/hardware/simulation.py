"""Opt-in synthetic hardware observations for development and tests."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from scarab.hardware.discovery import SerialPortObservation
from scarab.hardware.exceptions import HardwareDiscoveryError, HardwarePermissionError
from scarab.hardware.models import ConnectionStatus, DeviceObservation


@dataclass(frozen=True, slots=True)
class SimulatedScan:
    devices: tuple[DeviceObservation, ...]
    serial_ports: tuple[SerialPortObservation, ...] = ()
    error: str | None = None
    permission_denied: bool = False


class StaticSerialDiscovery:
    def __init__(self, ports: Sequence[SerialPortObservation] = ()) -> None:
        self._ports = tuple(ports)

    def discover(self) -> list[SerialPortObservation]:
        return list(self._ports)


class SimulatedDiscoveryBackend:
    is_simulated = True

    def __init__(self, scans: Sequence[SimulatedScan]) -> None:
        if not scans:
            raise ValueError("At least one simulated scan is required.")
        self._scans = tuple(scans)
        self._index = 0

    def _next(self) -> SimulatedScan:
        scan = self._scans[min(self._index, len(self._scans) - 1)]
        self._index += 1
        if scan.permission_denied:
            raise HardwarePermissionError("Simulated discovery permission denied.")
        if scan.error:
            raise HardwareDiscoveryError(scan.error)
        return scan

    def discover_usb(self) -> list[DeviceObservation]:
        return list(self._next().devices)

    def discover_serial_ports(self) -> list[SerialPortObservation]:
        index = max(0, self._index - 1)
        return list(self._scans[min(index, len(self._scans) - 1)].serial_ports)


def demo_scans() -> tuple[SimulatedScan, ...]:
    now = datetime.now(UTC)
    beetle = DeviceObservation(
        identity_key="simulation:usb:beetle",
        display_name="Simulated Leonardo-compatible board",
        manufacturer="Synthetic example",
        product="Simulated ATmega32U4 family",
        vendor_id=0x2341,
        product_id=0x8036,
        connection_location="SIM-1",
        serial_port_name="SIM-PORT-1",
        observed_at=now,
        is_simulated=True,
    )
    unknown = DeviceObservation(
        identity_key="simulation:usb:unknown",
        display_name="Unknown simulated USB device",
        observed_at=now,
        status=ConnectionStatus.UNKNOWN,
        is_simulated=True,
    )
    other = DeviceObservation(
        identity_key="simulation:usb:beetle-2",
        display_name=beetle.display_name,
        manufacturer=beetle.manufacturer,
        product=beetle.product,
        vendor_id=beetle.vendor_id,
        product_id=beetle.product_id,
        connection_location="SIM-2",
        observed_at=now,
        is_simulated=True,
    )
    return (
        SimulatedScan((beetle,), (SerialPortObservation("SIM-PORT-1", "Simulated port"),)),
        SimulatedScan((beetle, other), (SerialPortObservation("SIM-PORT-1", "Simulated port"),)),
        SimulatedScan((beetle, unknown)),
        SimulatedScan((beetle,)),
        SimulatedScan((beetle,), error="Simulated discovery failure"),
        SimulatedScan((beetle,), permission_denied=True),
        SimulatedScan((beetle,)),
    )


def create_simulated_backend() -> SimulatedDiscoveryBackend:
    return SimulatedDiscoveryBackend(demo_scans())

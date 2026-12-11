"""Read-only Linux USB discovery from sysfs."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from scarab.hardware.exceptions import HardwareDiscoveryError, HardwarePermissionError
from scarab.hardware.models import DeviceObservation
from scarab.hardware.platforms.base import PlatformDiscoveryBackend, SerialDiscovery


class LinuxDiscoveryBackend(PlatformDiscoveryBackend):
    def __init__(
        self, serial: SerialDiscovery, *, usb_devices: Path = Path("/sys/bus/usb/devices")
    ) -> None:
        super().__init__(serial)
        self._usb_devices = usb_devices

    def discover_usb(self) -> list[DeviceObservation]:
        if not self._usb_devices.exists():
            raise HardwareDiscoveryError("Linux USB sysfs is unavailable.")
        observed_at = datetime.now(UTC)
        observations: list[DeviceObservation] = []
        try:
            paths = sorted(path for path in self._usb_devices.iterdir() if ":" not in path.name)
        except PermissionError as error:
            raise HardwarePermissionError(
                "Permission denied while enumerating USB sysfs."
            ) from error
        for path in paths:
            try:
                vendor_id = _read_hex(path / "idVendor")
                product_id = _read_hex(path / "idProduct")
                if vendor_id is None or product_id is None:
                    continue
                product = _read_text(path / "product")
                manufacturer = _read_text(path / "manufacturer")
                location = _read_text(path / "devpath")
                bus = _read_text(path / "busnum")
                location = f"{bus or 'unknown'}-{location or path.name}"
                observations.append(
                    DeviceObservation(
                        identity_key=f"linux:{path.name}",
                        display_name=product or manufacturer or "Unknown USB device",
                        manufacturer=manufacturer,
                        product=product,
                        vendor_id=vendor_id,
                        product_id=product_id,
                        device_class=_read_hex(path / "bDeviceClass"),
                        device_subclass=_read_hex(path / "bDeviceSubClass"),
                        device_protocol=_read_hex(path / "bDeviceProtocol"),
                        connection_location=location,
                        usb_version=_read_text(path / "version"),
                        observed_at=observed_at,
                    )
                )
            except PermissionError as error:
                raise HardwarePermissionError(
                    f"Permission denied while reading USB device {path.name}."
                ) from error
        return observations


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8").replace("\x00", "").strip() or None
    except FileNotFoundError:
        return None


def _read_hex(path: Path) -> int | None:
    value = _read_text(path)
    if value is None:
        return None
    try:
        return int(value, 16)
    except ValueError:
        return None

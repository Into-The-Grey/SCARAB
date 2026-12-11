"""Read-only macOS USB discovery via the operating-system system_profiler utility."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime

from scarab.hardware.exceptions import (
    HardwareDiscoveryError,
    HardwareDiscoveryTimeout,
    HardwarePermissionError,
)
from scarab.hardware.models import DeviceObservation
from scarab.hardware.platforms.base import PlatformDiscoveryBackend, SerialDiscovery


class MacOSDiscoveryBackend(PlatformDiscoveryBackend):
    def __init__(self, serial: SerialDiscovery, *, timeout_seconds: float = 12.0) -> None:
        super().__init__(serial)
        self._timeout_seconds = timeout_seconds

    def discover_usb(self) -> list[DeviceObservation]:
        try:
            completed = subprocess.run(
                ["system_profiler", "SPUSBDataType", "-json"],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout_seconds,
            )
        except subprocess.TimeoutExpired as error:
            raise HardwareDiscoveryTimeout("macOS USB discovery timed out.") from error
        except PermissionError as error:
            raise HardwarePermissionError("macOS denied access to USB device metadata.") from error
        except OSError as error:
            raise HardwareDiscoveryError("system_profiler is unavailable.") from error
        if completed.returncode:
            raise HardwareDiscoveryError(
                f"system_profiler exited with status {completed.returncode}."
            )
        try:
            payload = json.loads(completed.stdout)
        except json.JSONDecodeError as error:
            raise HardwareDiscoveryError("system_profiler returned invalid JSON.") from error
        observations = []
        timestamp = datetime.now(UTC)
        for index, item in enumerate(_walk_devices(payload)):
            location_id = _first(item, "location_id", "locationID")
            product = _first(item, "product_name", "usb_product_name", "_name")
            manufacturer = _first(item, "manufacturer")
            location = _first(item, "location_id", "locationID")
            vendor_id = _parse_identifier(_first(item, "vendor_id", "vendorID"))
            product_id = _parse_identifier(_first(item, "product_id", "productID"))
            observations.append(
                DeviceObservation(
                    identity_key=f"macos:{location_id or index}",
                    display_name=product or manufacturer or "Unknown USB device",
                    manufacturer=manufacturer,
                    product=product,
                    vendor_id=vendor_id,
                    product_id=product_id,
                    device_class=_parse_identifier(_first(item, "device_class")),
                    device_subclass=_parse_identifier(_first(item, "device_subclass")),
                    device_protocol=_parse_identifier(_first(item, "device_protocol")),
                    connection_location=location,
                    usb_version=_first(item, "bcd_usb", "usb_version"),
                    observed_at=timestamp,
                )
            )
        return observations


def _walk_devices(value: object):
    if isinstance(value, dict):
        if any(key in value for key in ("vendor_id", "vendorID", "product_id", "productID")):
            yield value
        for child in value.values():
            yield from _walk_devices(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_devices(child)


def _first(mapping: dict[str, object], *keys: str) -> str | None:
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, str) and value.strip():
            return value.replace("\x00", "").strip()[:240]
    return None


def _parse_identifier(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value.strip(), 0)
    except ValueError:
        try:
            return int(value.strip(), 16)
        except ValueError:
            return None

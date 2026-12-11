"""Read-only Windows USB PnP discovery through the built-in PowerShell interface."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from datetime import UTC, datetime

from scarab.hardware.exceptions import (
    HardwareDiscoveryError,
    HardwareDiscoveryTimeout,
    HardwarePermissionError,
)
from scarab.hardware.models import DeviceObservation
from scarab.hardware.platforms.base import PlatformDiscoveryBackend, SerialDiscovery

_USB_DEVICE_QUERY = (
    "$ErrorActionPreference='Stop'; "
    "$items=Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB\\VID_*' }; "
    "$items | ForEach-Object { "
    "$paths=Get-PnpDeviceProperty -InstanceId $_.InstanceId "
    "-KeyName 'DEVPKEY_Device_LocationPaths' -ErrorAction SilentlyContinue; "
    "[pscustomobject]@{name=$_.FriendlyName;manufacturer=$_.Manufacturer;"
    "instance=$_.InstanceId;location=if($paths){$paths.Data[0]}else{$null}} "
    "} | ConvertTo-Json -Compress -Depth 3"
)
_VID_PID = re.compile(r"VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})")


class WindowsDiscoveryBackend(PlatformDiscoveryBackend):
    def __init__(self, serial: SerialDiscovery, *, timeout_seconds: float = 12.0) -> None:
        super().__init__(serial)
        self._timeout_seconds = timeout_seconds

    def discover_usb(self) -> list[DeviceObservation]:
        try:
            completed = subprocess.run(
                [
                    "powershell.exe",
                    "-NoLogo",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    _USB_DEVICE_QUERY,
                ],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout_seconds,
            )
        except subprocess.TimeoutExpired as error:
            raise HardwareDiscoveryTimeout("Windows USB discovery timed out.") from error
        except PermissionError as error:
            raise HardwarePermissionError(
                "Windows denied access to PnP device metadata."
            ) from error
        except OSError as error:
            raise HardwareDiscoveryError("PowerShell device enumeration is unavailable.") from error
        if completed.returncode:
            raise HardwareDiscoveryError(
                f"Windows device enumeration exited with status {completed.returncode}."
            )
        try:
            devices = json.loads(completed.stdout) if completed.stdout.strip() else []
        except json.JSONDecodeError as error:
            raise HardwareDiscoveryError(
                "Windows device enumeration returned invalid JSON."
            ) from error
        if isinstance(devices, dict):
            devices = [devices]
        if not isinstance(devices, list):
            raise HardwareDiscoveryError("Windows device enumeration returned an invalid shape.")
        timestamp = datetime.now(UTC)
        observations = []
        for item in devices:
            if not isinstance(item, dict):
                continue
            instance = item.get("instance")
            if not isinstance(instance, str):
                continue
            match = _VID_PID.search(instance)
            location = item.get("location")
            name = _safe(item.get("name")) or "Unknown USB device"
            manufacturer = _safe(item.get("manufacturer"))
            observations.append(
                DeviceObservation(
                    identity_key="windows:"
                    + hashlib.sha256(instance.encode("utf-8", errors="replace")).hexdigest(),
                    display_name=name,
                    manufacturer=manufacturer,
                    product=name,
                    vendor_id=int(match.group(1), 16) if match else None,
                    product_id=int(match.group(2), 16) if match else None,
                    connection_location=_safe(location),
                    observed_at=timestamp,
                )
            )
        return observations


def _safe(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    clean = value.replace("\x00", "").strip()
    return clean[:240] or None

"""Operating-system discovery adapters."""

from __future__ import annotations

import sys

from scarab.hardware.discovery import HardwareDiscoveryService, SerialPortEnumerator
from scarab.hardware.exceptions import HardwareDiscoveryError
from scarab.hardware.platforms.linux import LinuxDiscoveryBackend
from scarab.hardware.platforms.macos import MacOSDiscoveryBackend
from scarab.hardware.platforms.windows import WindowsDiscoveryBackend


def default_discovery_service() -> HardwareDiscoveryService:
    serial = SerialPortEnumerator()
    if sys.platform == "darwin":
        backend = MacOSDiscoveryBackend(serial)
    elif sys.platform.startswith("linux"):
        backend = LinuxDiscoveryBackend(serial)
    elif sys.platform == "win32":
        backend = WindowsDiscoveryBackend(serial)
    else:
        raise HardwareDiscoveryError(f"Hardware discovery is unsupported on {sys.platform}.")
    return HardwareDiscoveryService(backend)


__all__ = ["default_discovery_service"]

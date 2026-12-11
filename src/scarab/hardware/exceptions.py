"""Errors raised by passive hardware discovery and observation."""


class HardwareError(Exception):
    """Base class for expected hardware subsystem failures."""


class HardwareDiscoveryError(HardwareError):
    """The operating system could not enumerate hardware."""


class HardwareDiscoveryTimeout(HardwareDiscoveryError):
    """An operating-system discovery query exceeded its time limit."""


class HardwarePermissionError(HardwareDiscoveryError):
    """The operating system denied access to hardware metadata."""


class HardwareOperationCancelled(HardwareError):
    """A read-only hardware operation was cancelled at a safe checkpoint."""

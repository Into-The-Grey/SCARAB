"""Passive hardware inventory and observation interfaces."""

from scarab.hardware.identity import IdentificationResult, identify_device
from scarab.hardware.models import (
    ConnectionStatus,
    DeviceObservation,
    DiagnosticResult,
    IdentificationConfidence,
)

__all__ = [
    "ConnectionStatus",
    "DiagnosticResult",
    "DeviceObservation",
    "IdentificationConfidence",
    "IdentificationResult",
    "identify_device",
]

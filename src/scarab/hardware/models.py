"""Validated value objects shared by discovery and UI adapters."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum


class ConnectionStatus(StrEnum):
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    UNKNOWN = "unknown"


class IdentificationConfidence(StrEnum):
    UNKNOWN = "unknown"
    USER_ASSIGNED = "user_assigned"
    POSSIBLE_MATCH = "possible_match"
    PROBABLE_MATCH = "probable_match"
    VERIFIED_METADATA_MATCH = "verified_metadata_match"


class DiagnosticResult(StrEnum):
    PASSED = "passed"
    WARNING = "warning"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"
    NOT_TESTED = "not_tested"


def _bounded_text(value: str | None, field: str, limit: int) -> str | None:
    if value is None:
        return None
    clean = value.replace("\x00", "").strip()
    if len(clean) > limit:
        raise ValueError(f"{field} exceeds {limit} characters.")
    return clean or None


@dataclass(frozen=True, slots=True)
class DeviceObservation:
    """Untrusted, OS-reported device metadata; identifiers are never proof of authenticity."""

    identity_key: str
    display_name: str
    observed_at: datetime
    manufacturer: str | None = None
    product: str | None = None
    vendor_id: int | None = None
    product_id: int | None = None
    device_class: int | None = None
    device_subclass: int | None = None
    device_protocol: int | None = None
    connection_location: str | None = None
    serial_port_name: str | None = None
    interface_count: int | None = None
    usb_version: str | None = None
    status: ConnectionStatus = ConnectionStatus.CONNECTED
    is_simulated: bool = False

    def __post_init__(self) -> None:
        if not self.identity_key.strip():
            raise ValueError("A local observation key is required.")
        if not self.display_name.strip():
            raise ValueError("A device display name is required.")
        if self.observed_at.tzinfo is None:
            raise ValueError("Observation timestamps must include a timezone.")
        if self.observed_at.utcoffset() is None:
            raise ValueError("Observation timestamps must include a UTC offset.")
        if self.vendor_id is not None and not 0 <= self.vendor_id <= 0xFFFF:
            raise ValueError("Vendor ID must be a 16-bit value.")
        if self.product_id is not None and not 0 <= self.product_id <= 0xFFFF:
            raise ValueError("Product ID must be a 16-bit value.")
        for field in ("device_class", "device_subclass", "device_protocol"):
            value = getattr(self, field)
            if value is not None and not 0 <= value <= 0xFF:
                raise ValueError(f"{field.replace('_', ' ').capitalize()} must be an 8-bit value.")
        if self.interface_count is not None and self.interface_count < 0:
            raise ValueError("Interface count cannot be negative.")
        for field, limit in (
            ("identity_key", 512),
            ("display_name", 240),
            ("manufacturer", 160),
            ("product", 160),
            ("connection_location", 240),
            ("serial_port_name", 240),
            ("usb_version", 32),
        ):
            value = _bounded_text(getattr(self, field), field, limit)
            if field in {"identity_key", "display_name"} and value is None:
                raise ValueError(f"{field.replace('_', ' ').capitalize()} cannot be empty.")
            if value is not None:
                object.__setattr__(self, field, value)
        object.__setattr__(self, "observed_at", self.observed_at.astimezone(UTC))


@dataclass(frozen=True, slots=True)
class BoardProfileSpec:
    id: str
    name: str
    family: str
    profile_source: str
    verification_status: str
    manufacturer: str | None = None
    microcontroller: str | None = None
    architecture: str | None = None
    operating_voltage_v: float | None = None
    clock_frequency_hz: int | None = None
    flash_bytes: int | None = None
    sram_bytes: int | None = None
    eeprom_bytes: int | None = None
    usb_capabilities: str = ""
    reference_documentation: tuple[str, ...] = ()
    is_bundled: bool = False

    def __post_init__(self) -> None:
        if not self.id or len(self.id) > 80:
            raise ValueError("Profile ID must contain 1 to 80 characters.")
        if not self.name.strip() or len(self.name) > 160:
            raise ValueError("Profile name must contain 1 to 160 characters.")
        if not self.family.strip() or len(self.family) > 120:
            raise ValueError("Profile family must contain 1 to 120 characters.")
        if not self.profile_source or len(self.profile_source) > 32:
            raise ValueError("Profile source must contain 1 to 32 characters.")
        if not self.verification_status or len(self.verification_status) > 64:
            raise ValueError("Verification status must contain 1 to 64 characters.")
        for field in ("clock_frequency_hz", "flash_bytes", "sram_bytes", "eeprom_bytes"):
            value = getattr(self, field)
            if value is not None and value <= 0:
                raise ValueError(f"{field.replace('_', ' ').capitalize()} must be positive.")
        if self.operating_voltage_v is not None and self.operating_voltage_v <= 0:
            raise ValueError("Operating voltage must be positive.")
        if any(len(reference) > 1000 for reference in self.reference_documentation):
            raise ValueError("Reference documentation entries must not exceed 1,000 characters.")


def now_utc() -> datetime:
    return datetime.now(UTC)

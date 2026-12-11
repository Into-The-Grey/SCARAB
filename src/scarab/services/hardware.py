"""Persistence and inventory-management operations for passive hardware observations."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from threading import Event
from uuid import uuid4

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from scarab.database.manager import DatabaseManager
from scarab.hardware.discovery import DiscoverySnapshot
from scarab.hardware.exceptions import HardwareOperationCancelled
from scarab.hardware.identity import identify_device
from scarab.hardware.models import (
    BoardProfileSpec,
    ConnectionStatus,
    DeviceObservation,
    IdentificationConfidence,
)
from scarab.models.entities import AuditEvent
from scarab.models.hardware import (
    BoardProfileRecord,
    HardwareConnectionEventRecord,
    HardwareDiagnosticSessionRecord,
    HardwareInventoryRecord,
)


class HardwareInventoryService:
    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    def observe(
        self,
        snapshot: DiscoverySnapshot,
        *,
        persist_connection_history: bool = True,
        cancel_event: Event | None = None,
    ) -> list[str]:
        """Store device observations without matching by USB IDs or retaining serial numbers."""
        _check_cancelled(cancel_event)
        changed_ids: list[str] = []
        with self._database.session_scope() as session:
            profile_records = list(
                session.scalars(
                    select(BoardProfileRecord).where(BoardProfileRecord.is_archived.is_(False))
                )
            )
            profiles: list[BoardProfileSpec] = [
                _profile_spec(profile) for profile in profile_records
            ]
            existing_records = list(
                session.scalars(
                    select(HardwareInventoryRecord).where(
                        HardwareInventoryRecord.observation_key.is_not(None)
                    )
                )
            )
            known = {record.observation_key: record for record in existing_records}
            seen_keys: set[str] = set()
            for device in snapshot.devices:
                _check_cancelled(cancel_event)
                if device.is_simulated != snapshot.simulated:
                    raise ValueError("Hardware snapshot contains mixed observation sources.")
                record = known.get(device.identity_key)
                if record is not None and record.is_simulated != snapshot.simulated:
                    raise ValueError("Hardware observation key conflicts with a different source.")
                if device.identity_key in seen_keys:
                    continue
                seen_keys.add(device.identity_key)
                is_new = record is None
                if record is None:
                    record = HardwareInventoryRecord(
                        id=str(uuid4()),
                        display_name=device.display_name,
                        display_name_user_set=False,
                        observation_key=device.identity_key,
                        identification_confidence=IdentificationConfidence.UNKNOWN.value,
                        first_observed_at=device.observed_at,
                        last_observed_at=device.observed_at,
                    )
                    session.add(record)
                    session.flush()
                previous_connected = record.is_connected
                previous_metadata = _metadata(record)
                _apply_observation(record, device, profiles)
                record.last_observed_at = device.observed_at
                record.is_connected = device.status is ConnectionStatus.CONNECTED
                record.is_simulated = device.is_simulated
                changed_metadata = previous_metadata != _metadata(record)
                if is_new or previous_connected != record.is_connected or changed_metadata:
                    changed_ids.append(record.id)
                if persist_connection_history:
                    if record.is_connected and (is_new or not previous_connected):
                        _record_event(session, record, "connected", device, "Device connected")
                    elif not record.is_connected and previous_connected:
                        _record_event(
                            session, record, "disconnected", device, "Device disconnected"
                        )
                    elif changed_metadata and not is_new:
                        _record_event(
                            session, record, "metadata-changed", device, "Device metadata changed"
                        )
            for record in existing_records:
                _check_cancelled(cancel_event)
                if (
                    record.observation_key not in seen_keys
                    and record.is_connected
                    and record.is_simulated is snapshot.simulated
                ):
                    record.is_connected = False
                    record.last_observed_at = snapshot.observed_at
                    changed_ids.append(record.id)
                    if persist_connection_history:
                        _record_event(
                            session,
                            record,
                            "disconnected",
                            None,
                            "Device no longer appears in operating-system discovery",
                        )
            _check_cancelled(cancel_event)
        return changed_ids

    def create_manual(self, display_name: str, *, notes: str = "") -> str:
        name = _required_text(display_name, "Display name", 160)
        if len(notes) > 4000:
            raise ValueError("Inventory notes cannot exceed 4,000 characters.")
        identifier = str(uuid4())
        with self._database.session_scope() as session:
            session.add(
                HardwareInventoryRecord(
                    id=identifier,
                    display_name=name,
                    display_name_user_set=True,
                    identification_confidence=IdentificationConfidence.UNKNOWN.value,
                    first_observed_at=datetime.now(UTC),
                    last_observed_at=datetime.now(UTC),
                    user_notes=notes,
                )
            )
            _audit(session, "hardware-inventory-created", "Manual inventory record created")
        return identifier

    def rename(self, identifier: str, display_name: str) -> None:
        name = _required_text(display_name, "Display name", 160)
        with self._database.session_scope() as session:
            record = _get_inventory(session, identifier)
            record.display_name = name
            record.display_name_user_set = True
            _audit(session, "hardware-inventory-modified", "Inventory display name changed")

    def update_notes(self, identifier: str, notes: str) -> None:
        if len(notes) > 4000:
            raise ValueError("Inventory notes cannot exceed 4,000 characters.")
        with self._database.session_scope() as session:
            record = _get_inventory(session, identifier)
            record.user_notes = notes
            _audit(session, "hardware-inventory-modified", "Inventory notes changed")

    def assign_profile(self, identifier: str, profile_id: str | None) -> None:
        with self._database.session_scope() as session:
            record = _get_inventory(session, identifier)
            _assign_profile(session, record, profile_id)

    def save_details(self, identifier: str, name: str, notes: str, profile_id: str | None) -> None:
        name = _required_text(name, "Display name", 160)
        if len(notes) > 4000:
            raise ValueError("Inventory notes cannot exceed 4,000 characters.")
        with self._database.session_scope() as session:
            record = _get_inventory(session, identifier)
            if record.assigned_profile_id != profile_id:
                _assign_profile(session, record, profile_id)
            if record.display_name != name or record.user_notes != notes:
                if record.display_name != name:
                    record.display_name = name
                    record.display_name_user_set = True
                record.user_notes = notes
                _audit(session, "hardware-inventory-modified", "Inventory details changed")

    def set_favorite(self, identifier: str, is_favorite: bool) -> None:
        with self._database.session_scope() as session:
            record = _get_inventory(session, identifier)
            record.is_favorite = is_favorite
            _audit(session, "hardware-inventory-modified", "Inventory favorite state changed")

    def archive(self, identifier: str, *, archived: bool = True) -> None:
        with self._database.session_scope() as session:
            record = _get_inventory(session, identifier)
            record.is_archived = archived
            _audit(
                session,
                "hardware-inventory-archived" if archived else "hardware-inventory-restored",
                "Inventory record archived" if archived else "Inventory record restored",
            )

    def run_metadata_diagnostics(self, identifier: str) -> HardwareDiagnosticSessionRecord:
        """Record checks against saved metadata only; no device or serial port is opened."""
        started_at = datetime.now(UTC)
        with self._database.session_scope() as session:
            record = _get_inventory(session, identifier)
            findings = [
                {
                    "check": "inventory-record",
                    "result": "passed",
                    "summary": "The local inventory record is available.",
                },
                {
                    "check": "connection-state",
                    "result": "passed" if record.is_connected else "warning",
                    "summary": (
                        "The device appeared in the latest passive discovery."
                        if record.is_connected
                        else "The device is not currently present in passive discovery."
                    ),
                },
                {
                    "check": "device-descriptors",
                    "result": ("passed" if record.manufacturer or record.product else "warning"),
                    "summary": (
                        "Operating-system descriptors are available."
                        if record.manufacturer or record.product
                        else "No manufacturer or product descriptor is available."
                    ),
                },
                {
                    "check": "board-profile",
                    "result": "passed" if record.assigned_profile_id else "warning",
                    "summary": (
                        "A board profile is explicitly assigned."
                        if record.assigned_profile_id
                        else "No board profile is explicitly assigned."
                    ),
                },
            ]
            has_warnings = any(item["result"] == "warning" for item in findings)
            ended_at = datetime.now(UTC)
            result = HardwareDiagnosticSessionRecord(
                id=str(uuid4()),
                inventory_id=record.id,
                started_at=started_at,
                ended_at=ended_at,
                status="warning" if has_warnings else "passed",
                diagnostic_type="saved-metadata",
                observation_summary=json.dumps(findings, ensure_ascii=True),
                local_notes="Metadata-only checks; no device was opened or queried.",
                is_simulated=record.is_simulated,
            )
            session.add(result)
            _audit(
                session,
                "hardware-metadata-diagnostics-completed",
                "Saved hardware metadata was checked without opening the device",
            )
            return result

    def list_diagnostic_sessions(
        self, *, inventory_id: str | None = None, offset: int = 0, limit: int = 100
    ) -> list[HardwareDiagnosticSessionRecord]:
        _validate_page(offset, limit)
        statement = select(HardwareDiagnosticSessionRecord).order_by(
            HardwareDiagnosticSessionRecord.started_at.desc(),
            HardwareDiagnosticSessionRecord.id,
        )
        if inventory_id is not None:
            statement = statement.where(
                HardwareDiagnosticSessionRecord.inventory_id == inventory_id
            )
        with self._database.session_scope() as session:
            return list(session.scalars(statement.offset(offset).limit(limit)))

    def get_inventory(self, identifier: str) -> HardwareInventoryRecord:
        with self._database.session_scope() as session:
            return _get_inventory(session, identifier)

    def list_inventory(
        self,
        *,
        query: str = "",
        connected: bool | None = None,
        include_archived: bool = False,
        recent_first: bool = False,
        offset: int = 0,
        limit: int = 100,
    ) -> list[HardwareInventoryRecord]:
        _validate_page(offset, limit)
        statement = select(HardwareInventoryRecord).order_by(
            HardwareInventoryRecord.is_favorite.desc(),
        )
        if recent_first:
            statement = statement.order_by(HardwareInventoryRecord.last_observed_at.desc())
        statement = statement.order_by(
            HardwareInventoryRecord.display_name.collate("NOCASE"), HardwareInventoryRecord.id
        )
        if not include_archived:
            statement = statement.where(HardwareInventoryRecord.is_archived.is_(False))
        if connected is not None:
            statement = statement.where(HardwareInventoryRecord.is_connected.is_(connected))
        if query.strip():
            pattern = f"%{query.strip()}%"
            statement = statement.where(
                or_(
                    HardwareInventoryRecord.display_name.ilike(pattern),
                    HardwareInventoryRecord.manufacturer.ilike(pattern),
                    HardwareInventoryRecord.product.ilike(pattern),
                    HardwareInventoryRecord.connection_location.ilike(pattern),
                )
            )
        with self._database.session_scope() as session:
            return list(session.scalars(statement.offset(offset).limit(limit)))

    def list_connection_events(
        self,
        *,
        inventory_id: str | None = None,
        event_type: str | None = None,
        query: str = "",
        newest_first: bool = True,
        offset: int = 0,
        limit: int = 100,
    ) -> list[HardwareConnectionEventRecord]:
        _validate_page(offset, limit)
        timestamp = HardwareConnectionEventRecord.observed_at
        statement = (
            select(HardwareConnectionEventRecord)
            .options(joinedload(HardwareConnectionEventRecord.inventory_record))
            .order_by(
                timestamp.desc() if newest_first else timestamp.asc(),
                HardwareConnectionEventRecord.id,
            )
        )
        if inventory_id is not None:
            statement = statement.where(HardwareConnectionEventRecord.inventory_id == inventory_id)
        if event_type is not None:
            statement = statement.where(HardwareConnectionEventRecord.event_type == event_type)
        if query.strip():
            pattern = f"%{query.strip()}%"
            statement = statement.where(
                or_(
                    HardwareConnectionEventRecord.event_type.ilike(pattern),
                    HardwareConnectionEventRecord.summary.ilike(pattern),
                    HardwareConnectionEventRecord.observation_result.ilike(pattern),
                )
            )
        with self._database.session_scope() as session:
            return list(session.scalars(statement.offset(offset).limit(limit)))


def _profile_spec(record: BoardProfileRecord) -> BoardProfileSpec:
    references = json.loads(record.reference_documentation)
    if not isinstance(references, list) or not all(isinstance(item, str) for item in references):
        raise ValueError(f"Board profile {record.id} has invalid reference documentation.")
    return BoardProfileSpec(
        id=record.id,
        name=record.name,
        manufacturer=record.manufacturer,
        family=record.family,
        microcontroller=record.microcontroller,
        architecture=record.architecture,
        operating_voltage_v=record.operating_voltage_v,
        clock_frequency_hz=record.clock_frequency_hz,
        flash_bytes=record.flash_bytes,
        sram_bytes=record.sram_bytes,
        eeprom_bytes=record.eeprom_bytes,
        usb_capabilities=record.usb_capabilities,
        reference_documentation=tuple(references),
        profile_source=record.profile_source,
        verification_status=record.verification_status,
        is_bundled=record.is_bundled,
    )


def _apply_observation(
    record: HardwareInventoryRecord,
    device: DeviceObservation,
    profiles: list[BoardProfileSpec],
) -> None:
    record.observation_key = device.identity_key
    record.observed_identity = json.dumps(
        {"source": "operating-system", "device_key": device.identity_key},
        ensure_ascii=True,
        sort_keys=True,
    )
    if not record.display_name_user_set:
        record.display_name = device.display_name
    record.manufacturer = device.manufacturer
    record.product = device.product
    record.vendor_id = device.vendor_id
    record.product_id = device.product_id
    record.device_class = device.device_class
    record.device_subclass = device.device_subclass
    record.device_protocol = device.device_protocol
    record.connection_location = device.connection_location
    record.serial_port_name = device.serial_port_name
    record.interface_count = device.interface_count
    record.usb_version = device.usb_version
    record.is_simulated = device.is_simulated
    result = identify_device(device, profiles)
    if record.identification_confidence != IdentificationConfidence.USER_ASSIGNED.value:
        record.identification_confidence = result.confidence.value
        record.confidence_evidence = json.dumps(result.evidence, ensure_ascii=True)


def _metadata(record: HardwareInventoryRecord) -> tuple[object, ...]:
    return (
        record.display_name,
        record.manufacturer,
        record.product,
        record.vendor_id,
        record.product_id,
        record.device_class,
        record.device_subclass,
        record.device_protocol,
        record.connection_location,
        record.serial_port_name,
        record.interface_count,
        record.usb_version,
        record.identification_confidence,
        record.confidence_evidence,
    )


def _record_event(
    session: Session,
    record: HardwareInventoryRecord,
    event_type: str,
    device: DeviceObservation | None,
    summary: str,
) -> None:
    session.add(
        HardwareConnectionEventRecord(
            id=str(uuid4()),
            inventory_id=record.id,
            event_type=event_type,
            observed_at=device.observed_at if device is not None else datetime.now(UTC),
            observation_result="observed",
            summary=summary,
            is_simulated=record.is_simulated,
        )
    )
    _audit(session, f"hardware-device-{event_type}", summary)


def _audit(session: Session, event_type: str, summary: str) -> None:
    session.add(
        AuditEvent(
            event_type=event_type,
            event_category="Hardware",
            action=event_type,
            severity="info",
            result="success",
            details=json.dumps({"summary": summary}, ensure_ascii=True),
        )
    )


def _get_inventory(session: Session, identifier: str) -> HardwareInventoryRecord:
    record = session.get(HardwareInventoryRecord, identifier)
    if record is None:
        raise ValueError("The hardware inventory record does not exist.")
    return record


def _assign_profile(
    session: Session, record: HardwareInventoryRecord, profile_id: str | None
) -> None:
    if profile_id is not None:
        profile = session.get(BoardProfileRecord, profile_id)
        if profile is None or profile.is_archived:
            raise ValueError("Select an available board profile.")
    record.assigned_profile_id = profile_id
    record.identification_confidence = (
        IdentificationConfidence.USER_ASSIGNED.value
        if profile_id is not None
        else IdentificationConfidence.UNKNOWN.value
    )
    record.confidence_evidence = json.dumps(
        ["Board profile selected explicitly by the user."] if profile_id is not None else []
    )
    _audit(session, "hardware-device-profile-assigned", "Board profile assignment changed")


def _required_text(value: str, label: str, limit: int) -> str:
    clean = value.replace("\x00", "").strip()
    if not clean:
        raise ValueError(f"{label} is required.")
    if len(clean) > limit:
        raise ValueError(f"{label} cannot exceed {limit} characters.")
    return clean


def _validate_page(offset: int, limit: int) -> None:
    if offset < 0:
        raise ValueError("Page offset cannot be negative.")
    if not 1 <= limit <= 500:
        raise ValueError("Page size must be between 1 and 500.")


def _check_cancelled(cancel_event: Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise HardwareOperationCancelled("Hardware inventory update was cancelled.")

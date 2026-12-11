from dataclasses import replace
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from scarab.hardware.discovery import DiscoverySnapshot
from scarab.hardware.models import ConnectionStatus, DeviceObservation
from scarab.hardware.profiles import BoardProfileService
from scarab.models.entities import AuditEvent
from scarab.models.hardware import HardwareDiagnosticSessionRecord
from scarab.services.hardware import HardwareInventoryService


def device(
    identity: str,
    *,
    name: str = "Unknown device",
    port: str | None = None,
    connected: bool = True,
) -> DeviceObservation:
    return DeviceObservation(
        identity_key=identity,
        display_name=name,
        manufacturer="Example",
        product=name,
        vendor_id=0x1234,
        product_id=0x5678,
        serial_port_name=port,
        observed_at=datetime.now(UTC),
        status=ConnectionStatus.CONNECTED if connected else ConnectionStatus.DISCONNECTED,
    )


def snapshot(*devices: DeviceObservation, simulated: bool = False) -> DiscoverySnapshot:
    return DiscoverySnapshot(
        devices=devices,
        serial_ports=(),
        observed_at=datetime.now(UTC),
        simulated=simulated,
    )


def test_observation_persists_identity_and_suppresses_duplicate_connection_events(database):
    service = HardwareInventoryService(database)
    first = device("linux:1-1", name="Board", port="/dev/ttyUSB0")

    created = service.observe(snapshot(first))
    repeated = service.observe(snapshot(first))
    inventory = service.list_inventory()
    events = service.list_connection_events()

    assert len(created) == 1
    assert repeated == []
    assert len(inventory) == 1
    assert inventory[0].is_connected
    assert inventory[0].serial_port_name == "/dev/ttyUSB0"
    assert [event.event_type for event in events] == ["connected"]
    assert events[0].serial_port_name is None
    assert events[0].connection_location is None
    with database.session_scope() as session:
        audit = list(
            session.scalars(select(AuditEvent).where(AuditEvent.event_category == "Hardware"))
        )
    assert [event.event_type for event in audit] == ["hardware-device-connected"]
    assert "/dev/ttyUSB0" not in audit[0].details


def test_identical_usb_ids_do_not_merge_and_missing_device_gets_disconnected(database):
    service = HardwareInventoryService(database)
    service.observe(
        snapshot(
            device("linux:1-1", name="Board one"),
            device("linux:1-2", name="Board two"),
        )
    )
    service.observe(snapshot())

    inventory = service.list_inventory()
    assert len(inventory) == 2
    assert all(not record.is_connected for record in inventory)
    assert {event.event_type for event in service.list_connection_events()} == {
        "connected",
        "disconnected",
    }


def test_simulated_scan_does_not_disconnect_physical_inventory(database):
    service = HardwareInventoryService(database)
    physical = device("linux:1-1", name="Physical board")
    simulated = replace(device("simulation:1", name="Simulated board"), is_simulated=True)
    service.observe(snapshot(physical))

    service.observe(snapshot(simulated, simulated=True))

    inventory = {record.display_name: record for record in service.list_inventory()}
    assert inventory["Physical board"].is_connected
    assert inventory["Simulated board"].is_connected
    assert inventory["Simulated board"].is_simulated


def test_simulation_key_collision_rolls_back_without_modifying_physical_inventory(database):
    service = HardwareInventoryService(database)
    original = device("linux:1-1", name="Physical board", port="/dev/original")
    service.observe(snapshot(original))
    synthetic = replace(device("simulation:new"), is_simulated=True)
    collision = replace(original, is_simulated=True, serial_port_name="SYNTHETIC")
    with pytest.raises(ValueError, match="different source"):
        service.observe(snapshot(synthetic, collision, simulated=True))
    with pytest.raises(ValueError, match="mixed observation sources"):
        service.observe(snapshot(original, simulated=True))

    (record,) = service.list_inventory()
    assert record.is_connected and not record.is_simulated
    assert record.serial_port_name == "/dev/original"
    assert len(service.list_connection_events()) == 1


def test_connection_history_can_filter_by_event_type_and_text(database):
    service = HardwareInventoryService(database)
    observation = device("linux:1-1", name="Board")
    service.observe(snapshot(observation))
    service.observe(snapshot(replace(observation, manufacturer="Updated maker")))

    connected_events = service.list_connection_events(event_type="connected")
    assert [event.event_type for event in connected_events] == ["connected"]
    assert [event.event_type for event in service.list_connection_events(query="metadata")] == [
        "metadata-changed"
    ]


def test_inventory_rename_profile_notes_and_archive_survive_rescans(database):
    inventory_service = HardwareInventoryService(database)
    profile_service = BoardProfileService(database)
    profile = profile_service.list_profiles()[0]
    observation = device("linux:1-1", name="Observed USB name")
    inventory_service.observe(snapshot(observation))
    record = inventory_service.list_inventory()[0]
    inventory_service.rename(record.id, "My development board")
    inventory_service.assign_profile(record.id, profile.id)
    inventory_service.update_notes(record.id, "Owner note")
    inventory_service.set_favorite(record.id, True)
    inventory_service.observe(snapshot(observation))
    inventory_service.archive(record.id)

    assert inventory_service.list_inventory() == []
    saved = inventory_service.list_inventory(include_archived=True)[0]
    assert saved.display_name == "My development board"
    assert saved.assigned_profile_id == profile.id
    assert saved.identification_confidence == "user_assigned"
    assert saved.user_notes == "Owner note"
    assert saved.is_favorite and saved.is_archived
    inventory_service.archive(record.id, archived=False)
    assert inventory_service.list_inventory()[0].display_name == "My development board"


def test_connection_history_can_be_disabled_and_manual_inventory_is_persistent(database):
    service = HardwareInventoryService(database)
    service.observe(
        snapshot(device("linux:1-1")),
        persist_connection_history=False,
    )
    assert service.list_connection_events() == []
    with database.session_scope() as session:
        assert (
            session.scalar(select(AuditEvent).where(AuditEvent.event_category == "Hardware"))
            is None
        )

    identifier = service.create_manual("Bench board", notes="No OS observation yet")
    assert service.list_inventory(query="bench")[0].id == identifier
    with pytest.raises(ValueError, match="required"):
        service.rename(identifier, "\x00 ")
    with pytest.raises(ValueError, match="does not exist"):
        service.assign_profile("missing", None)


def test_metadata_diagnostics_are_read_only_and_persist_sanitized_results(database):
    service = HardwareInventoryService(database)
    identifier = service.create_manual("Bench board", notes="Local note")

    diagnostic = service.run_metadata_diagnostics(identifier)

    assert diagnostic.diagnostic_type == "saved-metadata"
    assert diagnostic.status == "warning"
    assert "no device was opened or queried" in diagnostic.local_notes
    assert len(service.list_diagnostic_sessions(inventory_id=identifier)) == 1
    with database.session_scope() as session:
        persisted = session.get(HardwareDiagnosticSessionRecord, diagnostic.id)
        assert persisted is not None
        assert "/dev/" not in persisted.observation_summary


def test_inventory_and_history_pagination_are_validated(database):
    service = HardwareInventoryService(database)
    for index in range(3):
        service.create_manual(f"Device {index}")

    assert len(service.list_inventory(limit=2)) == 2
    assert len(service.list_inventory(offset=2, limit=2)) == 1
    with pytest.raises(ValueError, match="Page size"):
        service.list_inventory(limit=501)
    with pytest.raises(ValueError, match="offset"):
        service.list_connection_events(offset=-1)

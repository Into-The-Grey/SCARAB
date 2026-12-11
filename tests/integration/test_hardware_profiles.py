from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from scarab.hardware.models import BoardProfileSpec
from scarab.hardware.profiles import BUNDLED_PROFILES, BoardProfileService
from scarab.models.hardware import HardwareInventoryRecord
from scarab.services.hardware import HardwareInventoryService


def test_bundled_profile_is_available_and_protected(database):
    service = BoardProfileService(database)
    service.seed_bundled_profiles()
    service.seed_bundled_profiles()
    profile = service.list_profiles()[0]

    assert profile.id == "hiletgo-beetle-atmega32u4"
    assert profile.microcontroller == "ATmega32U4"
    assert profile.flash_bytes == 32_768
    assert "unverified" in profile.verification_status
    with pytest.raises(ValueError, match="read-only"):
        service.update_custom(profile.id, name="Modified bundled profile")
    with pytest.raises(ValueError, match="cannot be archived"):
        service.archive_custom(profile.id)
    with (
        pytest.raises(IntegrityError, match="bundled board profiles are protected"),
        database.engine.begin() as connection,
    ):
        connection.execute(
            text("UPDATE board_profiles SET name='changed' WHERE id=:id"), {"id": profile.id}
        )


def test_custom_profile_can_be_created_edited_duplicated_and_archived(database):
    service = BoardProfileService(database)
    profile = BoardProfileSpec(
        id="local-example",
        name="Local example board",
        family="Custom",
        profile_source="user",
        verification_status="unverified",
    )
    identifier = service.create_custom(profile, user_notes="Owned locally")
    service.update_custom(
        identifier,
        name="Updated local example",
        reference_documentation=("https://example.invalid/reference",),
    )
    duplicate_id = service.duplicate(identifier)
    service.archive_custom(identifier)

    visible = {item.id: item for item in service.list_profiles()}
    archived = {item.id: item for item in service.list_profiles(include_archived=True)}
    assert identifier not in visible
    assert archived[identifier].is_archived
    assert visible[duplicate_id].name == "Updated local example (copy)"
    assert visible[duplicate_id].verification_status == "unverified"
    assert BUNDLED_PROFILES[0].is_bundled


def test_assigned_custom_profile_cannot_be_archived_until_unassigned(database):
    profiles = BoardProfileService(database)
    profile_id = profiles.create_custom(
        BoardProfileSpec(
            id="assigned-profile",
            name="Assigned profile",
            family="Custom",
            profile_source="user",
            verification_status="unverified",
        )
    )
    inventory = HardwareInventoryService(database)
    record_id = inventory.create_manual("Board")
    inventory.assign_profile(record_id, profile_id)

    with pytest.raises(ValueError, match="Unassign this profile"):
        profiles.archive_custom(profile_id)

    inventory.assign_profile(record_id, None)
    profiles.archive_custom(profile_id)
    assert profile_id not in {profile.id for profile in profiles.list_profiles()}


def test_hardware_inventory_relationships_persist_without_serial_number(database):
    profile_id = BoardProfileService(database).list_profiles()[0].id
    with database.session_scope() as session:
        inventory = HardwareInventoryRecord(
            id="inventory-one",
            display_name="Test board",
            assigned_profile_id=profile_id,
            identification_confidence="unknown",
            first_observed_at=datetime.now(UTC),
            last_observed_at=datetime.now(UTC),
        )
        session.add(inventory)
        session.flush()
        assert inventory.board_profile is not None
        assert inventory.board_profile.id == profile_id
    with database.engine.connect() as connection:
        columns = {
            row[1] for row in connection.execute(text("PRAGMA table_info(hardware_inventory)"))
        }
    assert "serial_number" not in columns


@pytest.mark.parametrize(
    "updates",
    [
        {"vendor_id": -1},
        {"product_id": 0x10000},
        {"device_class": 256},
        {"interface_count": -1},
        {"display_name": " "},
    ],
)
def test_device_observation_rejects_invalid_os_metadata(updates):
    from datetime import UTC, datetime

    from scarab.hardware.models import DeviceObservation

    values = {
        "identity_key": "usb:location",
        "display_name": "Unknown USB device",
        "observed_at": datetime.now(UTC),
    }
    values.update(updates)
    with pytest.raises(ValueError):
        DeviceObservation(**values)

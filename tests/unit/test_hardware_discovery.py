import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from scarab.hardware.discovery import HardwareDiscoveryService, SerialPortEnumerator
from scarab.hardware.exceptions import HardwareDiscoveryError, HardwarePermissionError
from scarab.hardware.identity import identify_device
from scarab.hardware.models import (
    BoardProfileSpec,
    DeviceObservation,
    IdentificationConfidence,
)
from scarab.hardware.platforms.linux import LinuxDiscoveryBackend
from scarab.hardware.platforms.macos import MacOSDiscoveryBackend
from scarab.hardware.platforms.windows import WindowsDiscoveryBackend
from scarab.hardware.profiles import BUNDLED_PROFILES
from scarab.hardware.simulation import (
    SimulatedDiscoveryBackend,
    SimulatedScan,
    create_simulated_backend,
)


class EmptySerial:
    def discover(self):
        return []


def test_serial_port_enumeration_is_metadata_only_and_omits_serial_number(monkeypatch):
    import scarab.hardware.discovery as discovery

    monkeypatch.setattr(
        discovery.list_ports,
        "comports",
        lambda **_kwargs: [
            SimpleNamespace(
                device="/dev/cu.usbmodem1",
                description="USB serial",
                manufacturer="Board maker",
                product="Development board",
                vid=0x2341,
                pid=0x8036,
                location="1-1",
                serial_number="private-value",
            )
        ],
    )

    ports = SerialPortEnumerator().discover()

    assert len(ports) == 1
    assert ports[0].device == "/dev/cu.usbmodem1"
    assert not hasattr(ports[0], "serial_number")


def test_linux_usb_discovery_reads_only_sysfs_and_reports_missing_fields(tmp_path):
    device = tmp_path / "1-2"
    device.mkdir()
    for key, value in {
        "idVendor": "2341",
        "idProduct": "8036",
        "product": "Example board",
        "bDeviceClass": "00",
        "bDeviceSubClass": "00",
        "bDeviceProtocol": "00",
        "busnum": "1",
        "devpath": "2",
    }.items():
        (device / key).write_text(value)

    devices = LinuxDiscoveryBackend(EmptySerial(), usb_devices=tmp_path).discover_usb()

    assert len(devices) == 1
    assert devices[0].vendor_id == 0x2341
    assert devices[0].connection_location == "1-2"
    assert devices[0].usb_version is None
    assert devices[0].serial_port_name is None
    assert list(tmp_path.iterdir())[0] == device


def test_linux_discovery_reports_missing_sysfs_and_permission_errors(tmp_path, monkeypatch):
    with pytest.raises(HardwareDiscoveryError, match="sysfs is unavailable"):
        LinuxDiscoveryBackend(EmptySerial(), usb_devices=tmp_path / "missing").discover_usb()

    (tmp_path / "present").mkdir()
    original = Path.iterdir

    def denied(path):
        if path == tmp_path:
            raise PermissionError
        yield from original(path)

    monkeypatch.setattr(Path, "iterdir", denied)
    with pytest.raises(HardwarePermissionError, match="Permission denied"):
        LinuxDiscoveryBackend(EmptySerial(), usb_devices=tmp_path).discover_usb()


def test_macos_profile_parser_does_not_require_or_return_serial_descriptors(monkeypatch):
    payload = {
        "SPUSBDataType": [
            {
                "_items": [
                    {
                        "_name": "USB device",
                        "manufacturer": "Maker",
                        "vendor_id": "0x2341",
                        "product_id": "0x8036",
                        "location_id": "0x14200000",
                        "serial_num": "not persisted",
                    }
                ]
            }
        ]
    }
    monkeypatch.setattr(
        "scarab.hardware.platforms.macos.subprocess.run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0, stdout=json.dumps(payload), stderr=""
        ),
    )

    devices = MacOSDiscoveryBackend(EmptySerial()).discover_usb()

    assert len(devices) == 1
    assert devices[0].vendor_id == 0x2341
    assert devices[0].product_id == 0x8036
    assert devices[0].identity_key == "macos:0x14200000"
    assert "not persisted" not in repr(devices[0])


def test_windows_pnp_parser_hashes_instance_identifier_and_skips_malformed_items(monkeypatch):
    payload = [
        {
            "name": "USB board",
            "manufacturer": "Maker",
            "instance": r"USB\VID_2341&PID_8036\serial-secret",
            "location": "USBROOT(0)#USB(2)",
        },
        {"name": "Malformed entry"},
    ]
    monkeypatch.setattr(
        "scarab.hardware.platforms.windows.subprocess.run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0, stdout=json.dumps(payload), stderr=""
        ),
    )

    devices = WindowsDiscoveryBackend(EmptySerial()).discover_usb()

    assert len(devices) == 1
    assert devices[0].vendor_id == 0x2341
    assert devices[0].product_id == 0x8036
    assert "serial-secret" not in devices[0].identity_key
    assert devices[0].connection_location == "USBROOT(0)#USB(2)"


def test_simulated_discovery_covers_multiple_identical_unknown_and_failures():
    service = HardwareDiscoveryService(create_simulated_backend())
    first = service.discover()
    second = service.discover()
    third = service.discover()

    assert first.simulated
    assert first.devices[0].is_simulated
    assert len(first.serial_ports) == 1
    assert len(second.devices) == 2
    assert second.devices[0].vendor_id == second.devices[1].vendor_id
    assert any(device.vendor_id is None for device in third.devices)
    assert service.discover().serial_ports == ()
    with pytest.raises(HardwareDiscoveryError, match="Simulated discovery failure"):
        service.discover()
    with pytest.raises(HardwarePermissionError):
        service.discover()
    assert service.discover().simulated


def test_empty_simulated_discovery_remains_explicitly_simulated():
    service = HardwareDiscoveryService(SimulatedDiscoveryBackend([SimulatedScan(())]))

    snapshot = service.discover()

    assert snapshot.simulated
    assert snapshot.devices == ()


def test_invalid_metadata_text_is_bounded_and_observation_time_is_normalized():
    device = DeviceObservation(
        identity_key="local\x00path",
        display_name=" Board\x00 ",
        observed_at=datetime(2026, 1, 1, tzinfo=UTC),
    )

    assert device.identity_key == "localpath"
    assert device.display_name == "Board"
    assert device.observed_at.utcoffset().total_seconds() == 0


def test_identification_uses_descriptor_text_not_vendor_product_ids():
    timestamp = datetime.now(UTC)
    id_only = DeviceObservation(
        identity_key="local:1",
        display_name="USB Device",
        observed_at=timestamp,
        vendor_id=0x2341,
        product_id=0x8036,
    )
    possible = DeviceObservation(
        identity_key="local:2",
        display_name="Leonardo-compatible board",
        observed_at=timestamp,
    )
    probable = DeviceObservation(
        identity_key="local:3",
        display_name="ATmega32U4 board",
        manufacturer="HiLetgo",
        product="Beetle ATmega32U4",
        observed_at=timestamp,
    )

    assert identify_device(id_only).confidence is IdentificationConfidence.UNKNOWN
    assert identify_device(possible).confidence is IdentificationConfidence.POSSIBLE_MATCH
    result = identify_device(probable)
    assert result.confidence is IdentificationConfidence.PROBABLE_MATCH
    assert result.suggested_profile_id == BUNDLED_PROFILES[0].id
    assert "authenticity" in result.evidence[-1]


def test_ambiguous_descriptor_matches_do_not_choose_a_profile():
    device = DeviceObservation(
        identity_key="local:ambiguous",
        display_name="Arduino compatible",
        product="ATmega32U4",
        observed_at=datetime.now(UTC),
    )
    profiles = (
        BoardProfileSpec(
            id="one",
            name="ATmega32U4 Board One",
            family="ATmega32U4",
            profile_source="test",
            verification_status="unverified",
        ),
        BoardProfileSpec(
            id="two",
            name="ATmega32U4 Board Two",
            family="ATmega32U4",
            profile_source="test",
            verification_status="unverified",
        ),
    )

    result = identify_device(device, profiles)

    assert result.ambiguous
    assert result.confidence is IdentificationConfidence.UNKNOWN
    assert result.suggested_profile_id is None

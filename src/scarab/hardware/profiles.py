"""Built-in informational board profiles and user-managed profile persistence."""

from __future__ import annotations

import json
from uuid import uuid4

from sqlalchemy import func, select

from scarab.database.manager import DatabaseManager
from scarab.hardware.models import BoardProfileSpec
from scarab.models.hardware import BoardProfileRecord, HardwareInventoryRecord

BUNDLED_PROFILES = (
    BoardProfileSpec(
        id="hiletgo-beetle-atmega32u4",
        name="HiLetgo Beetle ATmega32U4 (Leonardo-compatible)",
        manufacturer="HiLetgo",
        family="ATmega32U4 / Leonardo-compatible",
        microcontroller="ATmega32U4",
        architecture="AVR",
        flash_bytes=32_768,
        sram_bytes=2_560,
        eeprom_bytes=1_024,
        usb_capabilities="Native USB support; Leonardo-compatible family",
        reference_documentation=(
            "https://www.microchip.com/en-us/product/ATmega32U4",
            "https://docs.arduino.cc/hardware/leonardo/",
        ),
        profile_source="manufacturer-documentation",
        verification_status="mcu-specifications-verified-board-variant-unverified",
        is_bundled=True,
    ),
)


class BoardProfileService:
    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    def seed_bundled_profiles(self) -> None:
        with self._database.session_scope() as session:
            for profile in BUNDLED_PROFILES:
                if session.get(BoardProfileRecord, profile.id) is None:
                    session.add(self._record(profile))

    @staticmethod
    def _record(profile: BoardProfileSpec, *, user_notes: str = "") -> BoardProfileRecord:
        return BoardProfileRecord(
            id=profile.id,
            name=profile.name,
            manufacturer=profile.manufacturer,
            family=profile.family,
            microcontroller=profile.microcontroller,
            architecture=profile.architecture,
            operating_voltage_v=profile.operating_voltage_v,
            clock_frequency_hz=profile.clock_frequency_hz,
            flash_bytes=profile.flash_bytes,
            sram_bytes=profile.sram_bytes,
            eeprom_bytes=profile.eeprom_bytes,
            usb_capabilities=profile.usb_capabilities,
            reference_documentation=json.dumps(profile.reference_documentation),
            user_notes=user_notes,
            profile_source=profile.profile_source,
            verification_status=profile.verification_status,
            is_bundled=profile.is_bundled,
        )

    def list_profiles(self, *, include_archived: bool = False) -> list[BoardProfileRecord]:
        statement = select(BoardProfileRecord).order_by(
            BoardProfileRecord.is_bundled.desc(), BoardProfileRecord.name
        )
        if not include_archived:
            statement = statement.where(BoardProfileRecord.is_archived.is_(False))
        with self._database.session_scope() as session:
            return list(session.scalars(statement))

    def create_custom(self, profile: BoardProfileSpec, *, user_notes: str = "") -> str:
        if profile.is_bundled:
            raise ValueError("Custom profiles cannot claim bundled status.")
        identifier = str(uuid4())
        record = self._record(profile, user_notes=user_notes)
        record.id = identifier
        with self._database.session_scope() as session:
            session.add(record)
            session.flush()
        return identifier

    def update_custom(self, identifier: str, **changes: object) -> None:
        allowed = {
            "name",
            "manufacturer",
            "family",
            "microcontroller",
            "architecture",
            "operating_voltage_v",
            "clock_frequency_hz",
            "flash_bytes",
            "sram_bytes",
            "eeprom_bytes",
            "usb_capabilities",
            "reference_documentation",
            "user_notes",
            "verification_status",
        }
        if not changes or changes.keys() - allowed:
            raise ValueError("Only board-profile descriptive fields may be updated.")
        with self._database.session_scope() as session:
            record = session.get(BoardProfileRecord, identifier)
            if record is None:
                raise ValueError("The board profile does not exist.")
            if record.is_bundled:
                raise ValueError("Bundled board profiles are read-only.")
            if "reference_documentation" in changes:
                references = changes["reference_documentation"]
                if not isinstance(references, (list, tuple)) or not all(
                    isinstance(item, str) for item in references
                ):
                    raise ValueError("Reference documentation must be a sequence of strings.")
                changes["reference_documentation"] = json.dumps(references)
            for key, value in changes.items():
                setattr(record, key, value)

    def archive_custom(self, identifier: str) -> None:
        with self._database.session_scope() as session:
            record = session.get(BoardProfileRecord, identifier)
            if record is None:
                raise ValueError("The board profile does not exist.")
            if record.is_bundled:
                raise ValueError("Bundled board profiles cannot be archived.")
            if (
                session.scalar(
                    select(func.count())
                    .select_from(HardwareInventoryRecord)
                    .where(HardwareInventoryRecord.assigned_profile_id == identifier)
                )
                > 0
            ):
                raise ValueError("Unassign this profile from inventory before archiving it.")
            record.is_archived = True

    def duplicate(self, identifier: str, *, name: str | None = None) -> str:
        with self._database.session_scope() as session:
            source = session.get(BoardProfileRecord, identifier)
            if source is None:
                raise ValueError("The board profile does not exist.")
            duplicate = BoardProfileRecord(
                id=str(uuid4()),
                name=(name or f"{source.name} (copy)")[:160],
                manufacturer=source.manufacturer,
                family=source.family,
                microcontroller=source.microcontroller,
                architecture=source.architecture,
                operating_voltage_v=source.operating_voltage_v,
                clock_frequency_hz=source.clock_frequency_hz,
                flash_bytes=source.flash_bytes,
                sram_bytes=source.sram_bytes,
                eeprom_bytes=source.eeprom_bytes,
                usb_capabilities=source.usb_capabilities,
                reference_documentation=source.reference_documentation,
                user_notes=source.user_notes,
                profile_source="user",
                verification_status="unverified",
                is_bundled=False,
            )
            session.add(duplicate)
            session.flush()
            return duplicate.id

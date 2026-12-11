"""Persistence models for local hardware inventory and diagnostics."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from scarab.models.base import Base


def utc_now() -> datetime:
    return datetime.now(UTC)


class BoardProfileRecord(Base):
    __tablename__ = "board_profiles"
    __table_args__ = (
        Index("ix_board_profiles_archived", "is_archived"),
        Index("ix_board_profiles_bundled", "is_bundled"),
    )

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    manufacturer: Mapped[str | None] = mapped_column(String(120))
    family: Mapped[str] = mapped_column(String(120), nullable=False)
    microcontroller: Mapped[str | None] = mapped_column(String(120))
    architecture: Mapped[str | None] = mapped_column(String(80))
    operating_voltage_v: Mapped[float | None] = mapped_column(Float)
    clock_frequency_hz: Mapped[int | None] = mapped_column(Integer)
    flash_bytes: Mapped[int | None] = mapped_column(Integer)
    sram_bytes: Mapped[int | None] = mapped_column(Integer)
    eeprom_bytes: Mapped[int | None] = mapped_column(Integer)
    usb_capabilities: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reference_documentation: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    user_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    profile_source: Mapped[str] = mapped_column(String(32), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(64), nullable=False)
    is_bundled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    modified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    inventory_records: Mapped[list[HardwareInventoryRecord]] = relationship(
        back_populates="board_profile"
    )


class HardwareInventoryRecord(Base):
    __tablename__ = "hardware_inventory"
    __table_args__ = (
        Index("ix_hardware_inventory_last_observed", "last_observed_at"),
        Index("ix_hardware_inventory_profile", "assigned_profile_id"),
        Index("ix_hardware_inventory_connected", "is_connected"),
        Index("ix_hardware_inventory_archived", "is_archived"),
        Index("uq_hardware_inventory_observation_key", "observation_key", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    display_name_user_set: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    observation_key: Mapped[str | None] = mapped_column(String(512))
    observed_identity: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    assigned_profile_id: Mapped[str | None] = mapped_column(
        ForeignKey("board_profiles.id", ondelete="SET NULL")
    )
    manufacturer: Mapped[str | None] = mapped_column(String(160))
    product: Mapped[str | None] = mapped_column(String(160))
    vendor_id: Mapped[int | None] = mapped_column(Integer)
    product_id: Mapped[int | None] = mapped_column(Integer)
    device_class: Mapped[int | None] = mapped_column(Integer)
    device_subclass: Mapped[int | None] = mapped_column(Integer)
    device_protocol: Mapped[int | None] = mapped_column(Integer)
    connection_location: Mapped[str | None] = mapped_column(String(240))
    serial_port_name: Mapped[str | None] = mapped_column(String(240))
    interface_count: Mapped[int | None] = mapped_column(Integer)
    usb_version: Mapped[str | None] = mapped_column(String(32))
    identification_confidence: Mapped[str] = mapped_column(
        String(32), nullable=False, default="unknown"
    )
    confidence_evidence: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    is_connected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    first_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    user_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    modified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    board_profile: Mapped[BoardProfileRecord | None] = relationship(
        back_populates="inventory_records"
    )
    connection_events: Mapped[list[HardwareConnectionEventRecord]] = relationship(
        back_populates="inventory_record", cascade="all, delete-orphan"
    )
    diagnostic_sessions: Mapped[list[HardwareDiagnosticSessionRecord]] = relationship(
        back_populates="inventory_record", cascade="all, delete-orphan"
    )


class HardwareConnectionEventRecord(Base):
    __tablename__ = "hardware_connection_events"
    __table_args__ = (
        Index("ix_hardware_connection_events_observed_at", "observed_at"),
        Index("ix_hardware_connection_events_type_time", "event_type", "observed_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    inventory_id: Mapped[str | None] = mapped_column(
        ForeignKey("hardware_inventory.id", ondelete="SET NULL")
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    connection_location: Mapped[str | None] = mapped_column(String(240))
    serial_port_name: Mapped[str | None] = mapped_column(String(240))
    observation_result: Mapped[str] = mapped_column(String(32), nullable=False)
    summary: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    inventory_record: Mapped[HardwareInventoryRecord | None] = relationship(
        back_populates="connection_events"
    )


class HardwareDiagnosticSessionRecord(Base):
    __tablename__ = "hardware_diagnostic_sessions"
    __table_args__ = (
        Index("ix_hardware_diagnostic_sessions_started_at", "started_at"),
        Index("ix_hardware_diagnostic_sessions_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    inventory_id: Mapped[str | None] = mapped_column(
        ForeignKey("hardware_inventory.id", ondelete="SET NULL")
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    diagnostic_type: Mapped[str] = mapped_column(String(48), nullable=False)
    observation_summary: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    local_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    inventory_record: Mapped[HardwareInventoryRecord | None] = relationship(
        back_populates="diagnostic_sessions"
    )

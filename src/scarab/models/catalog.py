"""Ordinary script catalog, tags, revisions, and recoverable drafts."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from scarab.models.base import Base
from scarab.models.entities import CategoryRecord, utc_now


class ReviewStatus(StrEnum):
    UNREVIEWED = "unreviewed"
    PENDING = "pending-review"
    REVIEWED = "reviewed"
    RESTRICTED = "restricted"
    ARCHIVED = "archived"


script_tags = Table(
    "script_tags",
    Base.metadata,
    Column(
        "script_id",
        String(36),
        ForeignKey("scripts.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "tag_id",
        String(36),
        ForeignKey("tags.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class TagRecord(Base):
    __tablename__ = "tags"
    __table_args__ = (
        UniqueConstraint("normalized_name", name="uq_tags_normalized_name"),
        Index("ix_tags_name", "name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    color: Mapped[str | None] = mapped_column(String(7))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    scripts: Mapped[list[ScriptRecord]] = relationship(secondary=script_tags, back_populates="tags")


class ScriptRecord(Base):
    __tablename__ = "scripts"
    __table_args__ = (
        Index("ix_scripts_name", "name"),
        Index("ix_scripts_category_id", "category_id"),
        Index("ix_scripts_risk_level", "risk_level"),
        Index("ix_scripts_review_status", "review_status"),
        Index("ix_scripts_favorite", "is_favorite"),
        Index("ix_scripts_archived", "is_archived"),
        Index("ix_scripts_deleted_at", "deleted_at"),
        Index("ix_scripts_modified_at", "modified_at"),
        Index("ix_scripts_last_opened_at", "last_opened_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category_id: Mapped[str] = mapped_column(
        ForeignKey("categories.identifier", ondelete="RESTRICT"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String(100), nullable=False, default="Any")
    language: Mapped[str] = mapped_column(String(60), nullable=False, default="Arduino C++")
    source_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    supported_boards: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    required_libraries: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    expected_behavior: Mapped[str] = mapped_column(Text, nullable=False, default="")
    risk_level: Mapped[int | None] = mapped_column(
        ForeignKey("risk_classifications.level", ondelete="RESTRICT")
    )
    category: Mapped[CategoryRecord] = relationship(lazy="joined")
    review_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ReviewStatus.UNREVIEWED.value
    )
    is_favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    modified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    last_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    current_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_draft: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_status_before_archive: Mapped[str | None] = mapped_column(String(32))
    author: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tags: Mapped[list[TagRecord]] = relationship(
        secondary=script_tags, back_populates="scripts", lazy="selectin"
    )
    revisions: Mapped[list[ScriptRevisionRecord]] = relationship(
        back_populates="script",
        cascade="all, delete-orphan",
        order_by="ScriptRevisionRecord.revision_number",
    )
    draft: Mapped[ScriptDraftRecord | None] = relationship(
        back_populates="script", cascade="all, delete-orphan", uselist=False
    )


class ScriptRevisionRecord(Base):
    __tablename__ = "script_revisions"
    __table_args__ = (
        UniqueConstraint("script_id", "revision_number", name="uq_script_revision_number"),
        Index("ix_script_revisions_script_id", "script_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    script_id: Mapped[str] = mapped_column(
        ForeignKey("scripts.id", ondelete="CASCADE"), nullable=False
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("script_revisions.id", ondelete="SET NULL")
    )
    author_label: Mapped[str | None] = mapped_column(String(120))
    creation_reason: Mapped[str] = mapped_column(String(32), nullable=False, default="manual_save")
    restoration_source_id: Mapped[str | None] = mapped_column(
        ForeignKey("script_revisions.id", ondelete="SET NULL")
    )
    source_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    change_summary: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    content_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_checksum: Mapped[str | None] = mapped_column(String(64))
    script: Mapped[ScriptRecord] = relationship(back_populates="revisions")


class ScriptDraftRecord(Base):
    __tablename__ = "script_drafts"
    __table_args__ = (
        UniqueConstraint("script_id", name="uq_script_draft_script_id"),
        Index("ix_script_drafts_autosaved_at", "last_autosaved_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    script_id: Mapped[str] = mapped_column(
        ForeignKey("scripts.id", ondelete="CASCADE"), nullable=False
    )
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    last_autosaved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    recovery_status: Mapped[str] = mapped_column(String(24), nullable=False, default="saved")
    base_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    script: Mapped[ScriptRecord] = relationship(back_populates="draft")

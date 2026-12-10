"""User-managed references and annotations for immutable historical snapshots."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from scarab.models.base import Base
from scarab.models.entities import utc_now


class RevisionReason(StrEnum):
    INITIAL = "initial"
    MANUAL_SAVE = "manual_save"
    METADATA_UPDATE = "metadata_update"
    IMPORT = "import"
    RESTORATION = "restoration"
    MIGRATION = "migration"
    CHECKPOINT = "checkpoint"
    LEGACY = "legacy"


class RevisionTitleRecord(Base):
    __tablename__ = "revision_titles"
    __table_args__ = (
        CheckConstraint(
            "(script_revision_id IS NOT NULL AND research_revision_id IS NULL) OR "
            "(script_revision_id IS NULL AND research_revision_id IS NOT NULL)",
            name="ck_revision_titles_single_target",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    script_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("script_revisions.id", ondelete="CASCADE"), unique=True
    )
    research_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("research_revisions.id", ondelete="CASCADE"), unique=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class HistoryCheckpointRecord(Base):
    __tablename__ = "history_checkpoints"
    __table_args__ = (
        CheckConstraint(
            "(record_type = 'script' AND script_id IS NOT NULL AND "
            "research_record_id IS NULL AND script_revision_id IS NOT NULL AND "
            "research_revision_id IS NULL) OR "
            "(record_type = 'research' AND research_record_id IS NOT NULL AND "
            "script_id IS NULL AND research_revision_id IS NOT NULL AND "
            "script_revision_id IS NULL)",
            name="ck_history_checkpoints_target",
        ),
        Index("ix_history_checkpoints_script", "script_id"),
        Index("ix_history_checkpoints_research", "research_record_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    record_type: Mapped[str] = mapped_column(String(16), nullable=False)
    script_id: Mapped[str | None] = mapped_column(ForeignKey("scripts.id", ondelete="CASCADE"))
    research_record_id: Mapped[str | None] = mapped_column(
        ForeignKey("research_records.id", ondelete="CASCADE")
    )
    script_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("script_revisions.id", ondelete="CASCADE")
    )
    research_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("research_revisions.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    annotation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class RevisionBookmarkRecord(Base):
    __tablename__ = "revision_bookmarks"
    __table_args__ = (
        CheckConstraint(
            "(script_revision_id IS NOT NULL AND research_revision_id IS NULL) OR "
            "(script_revision_id IS NULL AND research_revision_id IS NOT NULL)",
            name="ck_revision_bookmarks_target",
        ),
        UniqueConstraint("script_revision_id", name="uq_revision_bookmark_script"),
        UniqueConstraint("research_revision_id", name="uq_revision_bookmark_research"),
        Index("ix_revision_bookmarks_created", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    script_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("script_revisions.id", ondelete="CASCADE")
    )
    research_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("research_revisions.id", ondelete="CASCADE")
    )
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class RevisionAnnotationRecord(Base):
    __tablename__ = "revision_annotations"
    __table_args__ = (
        CheckConstraint(
            "(script_revision_id IS NOT NULL AND research_revision_id IS NULL) OR "
            "(script_revision_id IS NULL AND research_revision_id IS NOT NULL)",
            name="ck_revision_annotations_target",
        ),
        Index("ix_revision_annotations_script", "script_revision_id"),
        Index("ix_revision_annotations_research", "research_revision_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    script_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("script_revisions.id", ondelete="CASCADE")
    )
    research_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("research_revisions.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    author_label: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

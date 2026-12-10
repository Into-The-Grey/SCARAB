"""Documentation-only records for defensive security research."""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from scarab.models.base import Base
from scarab.models.catalog import ReviewStatus
from scarab.models.entities import utc_now


class ResearchRecord(Base):
    __tablename__ = "research_records"
    __table_args__ = (
        Index("ix_research_records_title", "title"),
        Index("ix_research_records_risk_level", "risk_level"),
        Index("ix_research_records_review_status", "review_status"),
        Index("ix_research_records_modified_at", "modified_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    observed_behavior: Mapped[str] = mapped_column(Text, nullable=False, default="")
    risk_level: Mapped[int] = mapped_column(
        ForeignKey("risk_classifications.level", ondelete="RESTRICT"), nullable=False, default=5
    )
    reference_urls: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    attack_ids: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    defensive_observations: Mapped[str] = mapped_column(Text, nullable=False, default="")
    detection_considerations: Mapped[str] = mapped_column(Text, nullable=False, default="")
    mitigation_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    review_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ReviewStatus.RESTRICTED.value
    )
    research_restrictions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    current_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    modified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class ResearchRevisionRecord(Base):
    __tablename__ = "research_revisions"
    __table_args__ = (Index("ix_research_revisions_record_id", "research_record_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    research_record_id: Mapped[str] = mapped_column(
        ForeignKey("research_records.id", ondelete="CASCADE"), nullable=False
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("research_revisions.id", ondelete="SET NULL")
    )
    creation_reason: Mapped[str] = mapped_column(String(32), nullable=False)
    restoration_source_id: Mapped[str | None] = mapped_column(
        ForeignKey("research_revisions.id", ondelete="SET NULL")
    )
    author_label: Mapped[str | None] = mapped_column(String(120))
    metadata_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_checksum: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    change_summary: Mapped[str] = mapped_column(String(500), nullable=False, default="")

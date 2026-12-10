"""Read-only integrity verification for local history and repository references."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from threading import Event

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from scarab.database.manager import DatabaseManager
from scarab.models.catalog import ScriptDraftRecord, ScriptRecord, ScriptRevisionRecord
from scarab.models.chronicle import (
    HistoryCheckpointRecord,
    RevisionAnnotationRecord,
    RevisionBookmarkRecord,
)
from scarab.models.research import ResearchRecord, ResearchRevisionRecord
from scarab.services.catalog import CatalogService


class IntegrityStatus(StrEnum):
    VERIFIED = "verified"
    PENDING = "pending"
    LEGACY = "legacy"
    WARNING = "warning"
    FAILURE = "failure"


@dataclass(frozen=True, slots=True)
class IntegrityFinding:
    code: str
    status: IntegrityStatus
    message: str
    record_type: str | None = None
    record_id: str | None = None
    revision_number: int | None = None


@dataclass(frozen=True, slots=True)
class IntegrityReport:
    started_at: datetime
    duration_ms: float
    counts: dict[str, int]
    findings: tuple[IntegrityFinding, ...]
    cancelled: bool = False

    @property
    def status(self) -> IntegrityStatus:
        if self.cancelled:
            return IntegrityStatus.PENDING
        statuses = {finding.status for finding in self.findings}
        for status in (
            IntegrityStatus.FAILURE,
            IntegrityStatus.WARNING,
            IntegrityStatus.LEGACY,
            IntegrityStatus.PENDING,
        ):
            if status in statuses:
                return status
        return IntegrityStatus.VERIFIED


class IntegrityService:
    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    def verify(self, cancel_event: Event | None = None) -> IntegrityReport:
        started = datetime.now(UTC)
        start_counter = time.perf_counter()
        findings: list[IntegrityFinding] = []
        counts = {
            "scripts": 0,
            "research_records": 0,
            "script_revisions": 0,
            "research_revisions": 0,
            "checkpoints": 0,
            "bookmarks": 0,
            "annotations": 0,
            "drafts": 0,
            "audit_events": 0,
        }
        self._database.record_event(
            "integrity-check-started",
            json.dumps({"started_at": started.isoformat()}, separators=(",", ":")),
        )
        cancelled = False

        with self._database.engine.connect() as connection:
            if self._cancelled(cancel_event):
                integrity_result = None
                foreign_key_errors = None
            else:
                integrity_result = (
                    connection.execute(text("PRAGMA integrity_check")).scalars().all()
                )
                foreign_key_errors = (
                    None
                    if self._cancelled(cancel_event)
                    else connection.execute(text("PRAGMA foreign_key_check")).all()
                )
            if integrity_result is not None and integrity_result != ["ok"]:
                findings.append(
                    IntegrityFinding(
                        "sqlite-integrity",
                        IntegrityStatus.FAILURE,
                        "SQLite reported structural integrity errors.",
                    )
                )
            elif integrity_result is not None:
                findings.append(
                    IntegrityFinding(
                        "sqlite-integrity",
                        IntegrityStatus.VERIFIED,
                        "SQLite structural integrity check passed.",
                    )
                )
            if foreign_key_errors:
                findings.append(
                    IntegrityFinding(
                        "foreign-key-integrity",
                        IntegrityStatus.FAILURE,
                        f"SQLite reported {len(foreign_key_errors)} foreign-key violation(s).",
                    )
                )
            elif foreign_key_errors is not None:
                findings.append(
                    IntegrityFinding(
                        "foreign-key-integrity",
                        IntegrityStatus.VERIFIED,
                        "No foreign-key violations were found.",
                    )
                )

        with self._database.session_scope() as session:
            counts.update(
                scripts=session.scalar(select(func.count()).select_from(ScriptRecord)) or 0,
                research_records=session.scalar(select(func.count()).select_from(ResearchRecord))
                or 0,
                script_revisions=session.scalar(
                    select(func.count()).select_from(ScriptRevisionRecord)
                )
                or 0,
                research_revisions=session.scalar(
                    select(func.count()).select_from(ResearchRevisionRecord)
                )
                or 0,
                checkpoints=session.scalar(
                    select(func.count()).select_from(HistoryCheckpointRecord)
                )
                or 0,
                bookmarks=session.scalar(select(func.count()).select_from(RevisionBookmarkRecord))
                or 0,
                annotations=session.scalar(
                    select(func.count()).select_from(RevisionAnnotationRecord)
                )
                or 0,
                drafts=session.scalar(select(func.count()).select_from(ScriptDraftRecord)) or 0,
            )

            scripts = list(session.execute(select(ScriptRecord.id, ScriptRecord.current_revision)))
            revision_findings_start = len(findings)
            cancelled = self._cancelled(cancel_event)
            if not cancelled:
                for record_id, current_revision in scripts:
                    if self._cancelled(cancel_event):
                        cancelled = True
                        break
                    revisions = list(
                        session.scalars(
                            select(ScriptRevisionRecord)
                            .where(ScriptRevisionRecord.script_id == record_id)
                            .order_by(ScriptRevisionRecord.revision_number)
                        )
                    )
                    expected_numbers = list(range(1, len(revisions) + 1))
                    actual_numbers = [item.revision_number for item in revisions]
                    if actual_numbers != expected_numbers or current_revision != len(revisions):
                        findings.append(
                            IntegrityFinding(
                                "script-revision-sequence",
                                IntegrityStatus.FAILURE,
                                "Script revision sequence or current revision reference "
                                "is inconsistent.",
                                "script",
                                record_id,
                            )
                        )
                    previous_id: str | None = None
                    for revision in revisions:
                        if self._cancelled(cancel_event):
                            cancelled = True
                            break
                        if revision.previous_revision_id != previous_id:
                            findings.append(
                                IntegrityFinding(
                                    "script-revision-parent",
                                    IntegrityStatus.FAILURE,
                                    "Revision does not reference the immediately preceding "
                                    "snapshot.",
                                    "script",
                                    record_id,
                                    revision.revision_number,
                                )
                            )
                        previous_id = revision.id
                        actual_content_checksum = hashlib.sha256(
                            revision.source_snapshot.encode("utf-8")
                        ).hexdigest()
                        if actual_content_checksum != revision.content_checksum:
                            findings.append(
                                IntegrityFinding(
                                    "script-content-checksum",
                                    IntegrityStatus.FAILURE,
                                    "Source snapshot checksum does not match stored content.",
                                    "script",
                                    record_id,
                                    revision.revision_number,
                                )
                            )
                        if revision.metadata_checksum is None:
                            findings.append(
                                IntegrityFinding(
                                    "script-metadata-checksum-legacy",
                                    IntegrityStatus.LEGACY,
                                    "Metadata checksum is unavailable for this legacy revision.",
                                    "script",
                                    record_id,
                                    revision.revision_number,
                                )
                            )
                        elif (
                            hashlib.sha256(revision.metadata_snapshot.encode("utf-8")).hexdigest()
                            != revision.metadata_checksum
                        ):
                            findings.append(
                                IntegrityFinding(
                                    "script-metadata-checksum",
                                    IntegrityStatus.FAILURE,
                                    "Metadata snapshot checksum does not match stored content.",
                                    "script",
                                    record_id,
                                    revision.revision_number,
                                )
                            )
                        self._check_metadata(
                            findings,
                            revision.metadata_snapshot,
                            {
                                "name",
                                "description",
                                "category_id",
                                "platform",
                                "language",
                                "review_status",
                            },
                            "script",
                            record_id,
                            revision.revision_number,
                        )

            if not cancelled:
                research_records = list(
                    session.execute(select(ResearchRecord.id, ResearchRecord.current_revision))
                )
                for record_id, current_revision in research_records:
                    if self._cancelled(cancel_event):
                        cancelled = True
                        break
                    revisions = list(
                        session.scalars(
                            select(ResearchRevisionRecord)
                            .where(ResearchRevisionRecord.research_record_id == record_id)
                            .order_by(ResearchRevisionRecord.revision_number)
                        )
                    )
                    if [item.revision_number for item in revisions] != list(
                        range(1, len(revisions) + 1)
                    ) or current_revision != len(revisions):
                        findings.append(
                            IntegrityFinding(
                                "research-revision-sequence",
                                IntegrityStatus.FAILURE,
                                "Research revision sequence or current revision reference "
                                "is inconsistent.",
                                "research",
                                record_id,
                            )
                        )
                    previous_id = None
                    for revision in revisions:
                        if self._cancelled(cancel_event):
                            cancelled = True
                            break
                        if revision.previous_revision_id != previous_id:
                            findings.append(
                                IntegrityFinding(
                                    "research-revision-parent",
                                    IntegrityStatus.FAILURE,
                                    "Research revision does not reference the previous snapshot.",
                                    "research",
                                    record_id,
                                    revision.revision_number,
                                )
                            )
                        previous_id = revision.id
                        if revision.metadata_checksum is None:
                            findings.append(
                                IntegrityFinding(
                                    "research-metadata-checksum-legacy",
                                    IntegrityStatus.LEGACY,
                                    "Research metadata checksum is unavailable.",
                                    "research",
                                    record_id,
                                    revision.revision_number,
                                )
                            )
                        elif (
                            hashlib.sha256(revision.metadata_snapshot.encode("utf-8")).hexdigest()
                            != revision.metadata_checksum
                        ):
                            findings.append(
                                IntegrityFinding(
                                    "research-metadata-checksum",
                                    IntegrityStatus.FAILURE,
                                    "Research metadata checksum does not match stored content.",
                                    "research",
                                    record_id,
                                    revision.revision_number,
                                )
                            )
                        try:
                            metadata = json.loads(revision.metadata_snapshot)
                        except json.JSONDecodeError:
                            metadata = {}
                        if isinstance(metadata, dict) and (
                            "source_text" in metadata or "source_snapshot" in metadata
                        ):
                            findings.append(
                                IntegrityFinding(
                                    "research-source-separation",
                                    IntegrityStatus.FAILURE,
                                    "Research history contains a prohibited source field.",
                                    "research",
                                    record_id,
                                    revision.revision_number,
                                )
                            )
                        self._check_metadata(
                            findings,
                            revision.metadata_snapshot,
                            {"title", "description", "observed_behavior", "review_status"},
                            "research",
                            record_id,
                            revision.revision_number,
                        )

            if not cancelled and not self._cancelled(cancel_event):
                if len(findings) == revision_findings_start:
                    findings.append(
                        IntegrityFinding(
                            "revision-verification",
                            IntegrityStatus.VERIFIED,
                            "Revision sequence, provenance and checksum checks passed.",
                        )
                    )
                self._check_reference_ownership(session, findings)
            if not cancelled and not self._cancelled(cancel_event):
                self._check_drafts(session, findings)
            if not cancelled and not self._cancelled(cancel_event):
                self._check_search_indexes(session, findings, cancel_event)
            cancelled = cancelled or self._cancelled(cancel_event)
            counts["audit_events"] = session.execute(
                text("SELECT count(*) FROM audit_events")
            ).scalar_one()

        if cancelled:
            findings.append(
                IntegrityFinding(
                    "verification-cancelled",
                    IntegrityStatus.PENDING,
                    "Verification was cancelled; remaining checks were not completed.",
                )
            )
        if not findings:
            findings.append(
                IntegrityFinding(
                    "repository-integrity",
                    IntegrityStatus.VERIFIED,
                    "Repository integrity checks completed.",
                )
            )
        duration_ms = (time.perf_counter() - start_counter) * 1000
        report = IntegrityReport(
            started_at=started,
            duration_ms=duration_ms,
            counts=counts,
            findings=tuple(findings),
            cancelled=cancelled,
        )
        self._database.record_event(
            "integrity-check-cancelled" if cancelled else "integrity-check-completed",
            json.dumps(
                {
                    "status": report.status.value,
                    "duration_ms": round(duration_ms, 2),
                    "findings": len(findings),
                },
                separators=(",", ":"),
            ),
        )
        return report

    @staticmethod
    def _cancelled(cancel_event: Event | None) -> bool:
        return cancel_event is not None and cancel_event.is_set()

    @staticmethod
    def _check_metadata(
        findings: list[IntegrityFinding],
        snapshot: str,
        required: set[str],
        record_type: str,
        record_id: str,
        revision_number: int,
    ) -> None:
        try:
            metadata = json.loads(snapshot)
        except json.JSONDecodeError:
            metadata = None
        if not isinstance(metadata, dict) or not required <= metadata.keys():
            findings.append(
                IntegrityFinding(
                    f"{record_type}-metadata-fields",
                    IntegrityStatus.FAILURE,
                    "Historical metadata is invalid or missing required fields.",
                    record_type,
                    record_id,
                    revision_number,
                )
            )

    @staticmethod
    def _check_reference_ownership(session, findings: list[IntegrityFinding]) -> None:
        checkpoints = session.scalars(select(HistoryCheckpointRecord))
        for checkpoint in checkpoints:
            if checkpoint.record_type == "script":
                revision = session.get(ScriptRevisionRecord, checkpoint.script_revision_id)
                valid = revision is not None and revision.script_id == checkpoint.script_id
            else:
                revision = session.get(ResearchRevisionRecord, checkpoint.research_revision_id)
                valid = (
                    revision is not None
                    and revision.research_record_id == checkpoint.research_record_id
                )
            if not valid:
                findings.append(
                    IntegrityFinding(
                        "checkpoint-reference",
                        IntegrityStatus.FAILURE,
                        "Checkpoint points to a revision outside its parent record.",
                        checkpoint.record_type,
                        checkpoint.script_id or checkpoint.research_record_id,
                    )
                )
        bookmarks = session.scalars(select(RevisionBookmarkRecord))
        for bookmark in bookmarks:
            revision = (
                session.get(ScriptRevisionRecord, bookmark.script_revision_id)
                if bookmark.script_revision_id
                else session.get(ResearchRevisionRecord, bookmark.research_revision_id)
            )
            if revision is None:
                findings.append(
                    IntegrityFinding(
                        "bookmark-reference",
                        IntegrityStatus.FAILURE,
                        "Bookmark points to a missing revision.",
                    )
                )
        annotations = session.scalars(select(RevisionAnnotationRecord))
        for annotation in annotations:
            revision = (
                session.get(ScriptRevisionRecord, annotation.script_revision_id)
                if annotation.script_revision_id
                else session.get(ResearchRevisionRecord, annotation.research_revision_id)
            )
            if revision is None:
                findings.append(
                    IntegrityFinding(
                        "annotation-reference",
                        IntegrityStatus.FAILURE,
                        "Annotation points to a missing revision.",
                    )
                )

    @staticmethod
    def _check_drafts(session, findings: list[IntegrityFinding]) -> None:
        for draft in session.scalars(select(ScriptDraftRecord)):
            script = session.get(ScriptRecord, draft.script_id)
            if script is None or draft.base_revision > script.current_revision:
                findings.append(
                    IntegrityFinding(
                        "draft-reference",
                        IntegrityStatus.FAILURE,
                        "Draft is detached from its script or references a future revision.",
                        "script",
                        draft.script_id,
                    )
                )
            elif draft.base_revision < script.current_revision:
                findings.append(
                    IntegrityFinding(
                        "draft-stale",
                        IntegrityStatus.WARNING,
                        "Draft is based on an older revision and requires conflict review.",
                        "script",
                        draft.script_id,
                    )
                )

    @staticmethod
    def _check_search_indexes(
        session: Session, findings: list[IntegrityFinding], cancel_event: Event | None
    ) -> None:
        for label in ("script", "research"):
            table = f"{label}_search"
            exists = session.execute(
                text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:name"),
                {"name": table},
            ).first()
            if exists is None:
                findings.append(
                    IntegrityFinding(
                        f"{label}-search-index-unavailable",
                        IntegrityStatus.PENDING,
                        "Optional full-text search index is unavailable; fallback search "
                        "remains enabled.",
                    )
                )
                continue
            indexed = {}
            duplicate_count = 0
            for row in session.execute(text(f"SELECT * FROM {table}")).mappings():
                if IntegrityService._cancelled(cancel_event):
                    return
                identifier = row["record_id"]
                duplicate_count += identifier in indexed
                indexed[identifier] = row
            missing_count = stale_count = 0
            expected_rows = (
                (
                    CatalogService.script_search_values(record)
                    for record in session.scalars(
                        select(ScriptRecord).where(ScriptRecord.deleted_at.is_(None))
                    )
                )
                if label == "script"
                else (
                    CatalogService.research_search_values(record)
                    for record in session.scalars(select(ResearchRecord))
                )
            )
            for expected in expected_rows:
                if IntegrityService._cancelled(cancel_event):
                    return
                actual = indexed.pop(expected["record_id"], None)
                if actual is None:
                    missing_count += 1
                    continue
                if label == "script":
                    # Tag ordering is not part of the FTS match contract.
                    tags_match = isinstance(actual["tags"], str) and sorted(
                        actual["tags"].split()
                    ) == sorted(expected["tags"].split())
                else:
                    tags_match = True
                stale_count += not tags_match or any(
                    actual[key] != value for key, value in expected.items() if key != "tags"
                )
            findings.append(
                IntegrityFinding(
                    f"{label}-search-index-consistency",
                    IntegrityStatus.WARNING
                    if missing_count or indexed or duplicate_count or stale_count
                    else IntegrityStatus.VERIFIED,
                    f"Search index: {missing_count} missing, {len(indexed)} orphaned, "
                    f"{duplicate_count} duplicate, and {stale_count} stale rows.",
                )
            )

    @staticmethod
    def sanitized_json(report: IntegrityReport) -> str:
        payload = {
            "status": report.status.value,
            "started_at": report.started_at.isoformat(),
            "duration_ms": round(report.duration_ms, 2),
            "cancelled": report.cancelled,
            "counts": report.counts,
            "findings": [
                {
                    "code": finding.code,
                    "status": finding.status.value,
                    "message": finding.message,
                    "record_type": finding.record_type,
                    "revision_number": finding.revision_number,
                }
                for finding in report.findings
            ],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)

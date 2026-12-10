"""Historical snapshots and user-managed Chronicle references."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from uuid import uuid4

from sqlalchemy import LargeBinary, Select, cast, func, select
from sqlalchemy.orm import Session

from scarab.database.manager import DatabaseManager
from scarab.models.catalog import ScriptRevisionRecord
from scarab.models.chronicle import (
    HistoryCheckpointRecord,
    RevisionAnnotationRecord,
    RevisionBookmarkRecord,
    RevisionReason,
    RevisionTitleRecord,
)
from scarab.models.entities import AuditEvent, utc_now
from scarab.models.research import ResearchRecord, ResearchRevisionRecord


class HistoryRecordType(StrEnum):
    SCRIPT = "script"
    RESEARCH = "research"


@dataclass(frozen=True, slots=True)
class TimelineEntry:
    event_id: str
    event_type: str
    summary: str
    created_at: datetime
    revision_id: str | None = None
    audit_event_id: int | None = None


@dataclass(frozen=True, slots=True)
class RetentionPreview:
    kept: tuple[int, ...]
    candidates: tuple[int, ...]
    snapshot_bytes: int
    candidate_bytes: int


class ChronicleService:
    """Owns mutable labels and references around immutable historical snapshots."""

    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    @staticmethod
    def _record_type(value: HistoryRecordType | str) -> HistoryRecordType:
        try:
            return HistoryRecordType(value)
        except ValueError as error:
            raise ValueError(f"Unknown history record type: {value}") from error

    @staticmethod
    def _audit(
        session: Session,
        event_type: str,
        record_type: HistoryRecordType,
        record_id: str,
        *,
        revision_id: str | None = None,
        **metadata: object,
    ) -> None:
        details = {
            "record_id": record_id,
            "record_type": record_type.value,
            **metadata,
        }
        category = {
            "checkpoint": "Checkpoint",
            "bookmark": "Bookmark",
            "annotation": "Annotation",
            "revision": "Revision",
            "research": "Documentation",
        }
        session.add(
            AuditEvent(
                event_type=event_type,
                event_category=category.get(event_type.split("-", 1)[0], "Repository"),
                action=event_type,
                record_id=record_id,
                revision_id=revision_id,
                severity="info",
                result="success",
                details=json.dumps(details, ensure_ascii=False, sort_keys=True),
            )
        )

    @staticmethod
    def _revision_query(
        record_type: HistoryRecordType, record_id: str, revision_number: int
    ) -> Select[tuple[ScriptRevisionRecord]] | Select[tuple[ResearchRevisionRecord]]:
        if record_type is HistoryRecordType.SCRIPT:
            return select(ScriptRevisionRecord).where(
                ScriptRevisionRecord.script_id == record_id,
                ScriptRevisionRecord.revision_number == revision_number,
            )
        return select(ResearchRevisionRecord).where(
            ResearchRevisionRecord.research_record_id == record_id,
            ResearchRevisionRecord.revision_number == revision_number,
        )

    def list_revisions(
        self, record_type: HistoryRecordType | str, record_id: str, *, descending: bool = True
    ) -> list[ScriptRevisionRecord | ResearchRevisionRecord]:
        kind = self._record_type(record_type)
        model = ScriptRevisionRecord if kind is HistoryRecordType.SCRIPT else ResearchRevisionRecord
        owner = model.script_id if kind is HistoryRecordType.SCRIPT else model.research_record_id
        order = model.revision_number.desc() if descending else model.revision_number.asc()
        with self._database.session_scope() as session:
            return list(session.scalars(select(model).where(owner == record_id).order_by(order)))

    def get_snapshot(
        self, record_type: HistoryRecordType | str, record_id: str, revision_number: int
    ) -> dict[str, object]:
        kind = self._record_type(record_type)
        with self._database.session_scope() as session:
            revision = session.scalar(self._revision_query(kind, record_id, revision_number))
            if revision is None:
                raise ValueError("The requested historical revision does not exist.")
            metadata = json.loads(revision.metadata_snapshot)
            if kind is HistoryRecordType.SCRIPT:
                return {"source_text": revision.source_snapshot, "metadata": metadata}
            return {"metadata": metadata}

    def preview_retention(
        self, record_type: HistoryRecordType | str, record_id: str, keep_latest: int
    ) -> RetentionPreview:
        """Preview a keep-latest policy without changing snapshots or references."""
        if keep_latest < 0:
            raise ValueError("Keep all revisions or specify a positive count.")
        kind = self._record_type(record_type)
        model = ScriptRevisionRecord if kind is HistoryRecordType.SCRIPT else ResearchRevisionRecord
        owner = model.script_id if kind is HistoryRecordType.SCRIPT else model.research_record_id
        checkpoint = HistoryCheckpointRecord
        bookmark = RevisionBookmarkRecord
        annotation = RevisionAnnotationRecord
        title = RevisionTitleRecord
        size = func.length(cast(model.metadata_snapshot, LargeBinary))
        if model is ScriptRevisionRecord:
            size += func.length(cast(ScriptRevisionRecord.source_snapshot, LargeBinary))
        with self._database.session_scope() as session:
            revisions = session.execute(
                select(
                    model.id, model.revision_number, model.restoration_source_id, size.label("size")
                )
                .where(owner == record_id)
                .order_by(model.revision_number.desc())
            ).all()
            protected = {row.id for row in (revisions[:keep_latest] if keep_latest else revisions)}
            protected.update(row.restoration_source_id for row in revisions)
            for reference in (checkpoint, bookmark, annotation, title):
                target = (
                    reference.script_revision_id
                    if kind is HistoryRecordType.SCRIPT
                    else reference.research_revision_id
                )
                protected.update(
                    session.scalars(
                        select(target).where(target.in_(select(model.id).where(owner == record_id)))
                    )
                )
        return RetentionPreview(
            kept=tuple(row.revision_number for row in revisions if row.id in protected),
            candidates=tuple(row.revision_number for row in revisions if row.id not in protected),
            snapshot_bytes=sum(row.size for row in revisions),
            candidate_bytes=sum(row.size for row in revisions if row.id not in protected),
        )

    def revision_title(self, record_type: HistoryRecordType | str, revision_id: str) -> str | None:
        kind = self._record_type(record_type)
        target = (
            RevisionTitleRecord.script_revision_id
            if kind is HistoryRecordType.SCRIPT
            else RevisionTitleRecord.research_revision_id
        )
        with self._database.session_scope() as session:
            title = session.scalar(select(RevisionTitleRecord.title).where(target == revision_id))
            return title

    def revision_titles(
        self, record_type: HistoryRecordType | str, revision_ids: list[str]
    ) -> dict[str, str]:
        if not revision_ids:
            return {}
        kind = self._record_type(record_type)
        target = (
            RevisionTitleRecord.script_revision_id
            if kind is HistoryRecordType.SCRIPT
            else RevisionTitleRecord.research_revision_id
        )
        with self._database.session_scope() as session:
            rows = session.execute(
                select(target, RevisionTitleRecord.title).where(target.in_(revision_ids))
            )
            return {revision_id: title for revision_id, title in rows}

    def set_revision_title(
        self,
        record_type: HistoryRecordType | str,
        record_id: str,
        revision_id: str,
        title: str,
    ) -> None:
        kind = self._record_type(record_type)
        clean_title = " ".join(title.split())
        if not clean_title or len(clean_title) > 200:
            raise ValueError("Revision title must contain 1 to 200 characters.")
        with self._database.session_scope() as session:
            revision, target, owner_id = self._get_revision_by_id(
                session, kind, record_id, revision_id
            )
            label = session.scalar(select(RevisionTitleRecord).where(target == revision.id))
            if label is None:
                label = RevisionTitleRecord(
                    id=str(uuid4()),
                    script_revision_id=(revision.id if kind is HistoryRecordType.SCRIPT else None),
                    research_revision_id=(
                        revision.id if kind is HistoryRecordType.RESEARCH else None
                    ),
                    title=clean_title,
                )
                session.add(label)
            else:
                label.title = clean_title
                label.updated_at = utc_now()
            self._audit(
                session,
                "revision-title-updated",
                kind,
                owner_id,
                revision_id=revision_id,
            )

    def list_checkpoints(
        self, record_type: HistoryRecordType | str, record_id: str
    ) -> list[HistoryCheckpointRecord]:
        kind = self._record_type(record_type)
        owner = (
            HistoryCheckpointRecord.script_id
            if kind is HistoryRecordType.SCRIPT
            else HistoryCheckpointRecord.research_record_id
        )
        with self._database.session_scope() as session:
            return list(
                session.scalars(
                    select(HistoryCheckpointRecord)
                    .where(owner == record_id)
                    .order_by(HistoryCheckpointRecord.created_at.desc())
                )
            )

    def create_checkpoint(
        self,
        record_type: HistoryRecordType | str,
        record_id: str,
        revision_number: int,
        name: str,
        *,
        description: str = "",
        annotation: str = "",
    ) -> HistoryCheckpointRecord:
        kind = self._record_type(record_type)
        clean_name = " ".join(name.split())
        if not clean_name or len(clean_name) > 120:
            raise ValueError("Checkpoint name must contain 1 to 120 characters.")
        if len(description) > 20_000 or len(annotation) > 20_000:
            raise ValueError(
                "Checkpoint description and annotation must be 20,000 characters or fewer."
            )
        with self._database.session_scope() as session:
            revision = session.scalar(self._revision_query(kind, record_id, revision_number))
            if revision is None:
                raise ValueError("A checkpoint must reference a revision of its parent record.")
            owner = (
                HistoryCheckpointRecord.script_id
                if kind is HistoryRecordType.SCRIPT
                else HistoryCheckpointRecord.research_record_id
            )
            duplicate = session.scalar(
                select(HistoryCheckpointRecord.id).where(
                    owner == record_id,
                    func.lower(HistoryCheckpointRecord.name) == clean_name.casefold(),
                )
            )
            if duplicate:
                raise ValueError("A checkpoint with that name already exists for this record.")
            checkpoint = HistoryCheckpointRecord(
                id=str(uuid4()),
                record_type=kind.value,
                script_id=record_id if kind is HistoryRecordType.SCRIPT else None,
                research_record_id=record_id if kind is HistoryRecordType.RESEARCH else None,
                script_revision_id=(revision.id if kind is HistoryRecordType.SCRIPT else None),
                research_revision_id=(revision.id if kind is HistoryRecordType.RESEARCH else None),
                name=clean_name,
                description=description.strip(),
                annotation=annotation.strip(),
            )
            session.add(checkpoint)
            self._audit(
                session,
                "checkpoint-created",
                kind,
                record_id,
                revision_id=revision.id,
                checkpoint_id=checkpoint.id,
                name=clean_name,
            )
            session.flush()
            return checkpoint

    def update_checkpoint(
        self,
        checkpoint_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        annotation: str | None = None,
    ) -> HistoryCheckpointRecord:
        with self._database.session_scope() as session:
            checkpoint = session.get(HistoryCheckpointRecord, checkpoint_id)
            if checkpoint is None:
                raise ValueError("The checkpoint no longer exists.")
            kind = HistoryRecordType(checkpoint.record_type)
            record_id = checkpoint.script_id or checkpoint.research_record_id
            if record_id is None:
                raise ValueError("The checkpoint parent record is missing.")
            if name is not None:
                clean_name = " ".join(name.split())
                if not clean_name or len(clean_name) > 120:
                    raise ValueError("Checkpoint name must contain 1 to 120 characters.")
                owner = (
                    HistoryCheckpointRecord.script_id
                    if kind is HistoryRecordType.SCRIPT
                    else HistoryCheckpointRecord.research_record_id
                )
                duplicate = session.scalar(
                    select(HistoryCheckpointRecord.id).where(
                        owner == record_id,
                        func.lower(HistoryCheckpointRecord.name) == clean_name.casefold(),
                        HistoryCheckpointRecord.id != checkpoint_id,
                    )
                )
                if duplicate:
                    raise ValueError("A checkpoint with that name already exists for this record.")
                checkpoint.name = clean_name
            if description is not None:
                if len(description) > 20_000:
                    raise ValueError("Checkpoint description must be 20,000 characters or fewer.")
                checkpoint.description = description.strip()
            if annotation is not None:
                if len(annotation) > 20_000:
                    raise ValueError("Checkpoint annotation must be 20,000 characters or fewer.")
                checkpoint.annotation = annotation.strip()
            checkpoint.updated_at = utc_now()
            self._audit(
                session,
                "checkpoint-modified",
                kind,
                record_id,
                revision_id=checkpoint.script_revision_id or checkpoint.research_revision_id,
                checkpoint_id=checkpoint.id,
                name=checkpoint.name,
            )
            return checkpoint

    def delete_checkpoint(self, checkpoint_id: str) -> None:
        with self._database.session_scope() as session:
            checkpoint = session.get(HistoryCheckpointRecord, checkpoint_id)
            if checkpoint is None:
                return
            kind = HistoryRecordType(checkpoint.record_type)
            record_id = checkpoint.script_id or checkpoint.research_record_id
            if record_id is not None:
                self._audit(
                    session,
                    "checkpoint-deleted",
                    kind,
                    record_id,
                    revision_id=checkpoint.script_revision_id or checkpoint.research_revision_id,
                    checkpoint_id=checkpoint.id,
                    name=checkpoint.name,
                )
            session.delete(checkpoint)

    def add_bookmark(
        self,
        record_type: HistoryRecordType | str,
        record_id: str,
        revision_id: str,
        *,
        note: str = "",
    ) -> RevisionBookmarkRecord:
        kind = self._record_type(record_type)
        if len(note) > 20_000:
            raise ValueError("Bookmark note must be 20,000 characters or fewer.")
        with self._database.session_scope() as session:
            revision, _title_target, owner_id = self._get_revision_by_id(
                session, kind, record_id, revision_id
            )
            bookmark_target = (
                RevisionBookmarkRecord.script_revision_id
                if kind is HistoryRecordType.SCRIPT
                else RevisionBookmarkRecord.research_revision_id
            )
            existing = session.scalar(
                select(RevisionBookmarkRecord).where(bookmark_target == revision.id)
            )
            if existing is not None:
                existing.note = note.strip()
                bookmark = existing
                event_type = "bookmark-modified"
            else:
                bookmark = RevisionBookmarkRecord(
                    id=str(uuid4()),
                    script_revision_id=(revision.id if kind is HistoryRecordType.SCRIPT else None),
                    research_revision_id=(
                        revision.id if kind is HistoryRecordType.RESEARCH else None
                    ),
                    note=note.strip(),
                )
                session.add(bookmark)
                event_type = "bookmark-created"
            self._audit(
                session,
                event_type,
                kind,
                owner_id,
                revision_id=revision.id,
                bookmark_id=bookmark.id,
            )
            session.flush()
            return bookmark

    def remove_bookmark(self, record_type: HistoryRecordType | str, revision_id: str) -> None:
        kind = self._record_type(record_type)
        target = (
            RevisionBookmarkRecord.script_revision_id
            if kind is HistoryRecordType.SCRIPT
            else RevisionBookmarkRecord.research_revision_id
        )
        with self._database.session_scope() as session:
            bookmark = session.scalar(select(RevisionBookmarkRecord).where(target == revision_id))
            if bookmark is None:
                return
            revision, owner_id = self._revision_owner(session, kind, revision_id)
            self._audit(
                session,
                "bookmark-removed",
                kind,
                owner_id,
                revision_id=revision_id,
                bookmark_id=bookmark.id,
            )
            session.delete(bookmark)

    def bookmarked_revision_ids(
        self, record_type: HistoryRecordType | str, record_id: str
    ) -> set[str]:
        kind = self._record_type(record_type)
        if kind is HistoryRecordType.SCRIPT:
            statement = (
                select(RevisionBookmarkRecord.script_revision_id)
                .join(
                    ScriptRevisionRecord,
                    ScriptRevisionRecord.id == RevisionBookmarkRecord.script_revision_id,
                )
                .where(ScriptRevisionRecord.script_id == record_id)
            )
        else:
            statement = (
                select(RevisionBookmarkRecord.research_revision_id)
                .join(
                    ResearchRevisionRecord,
                    ResearchRevisionRecord.id == RevisionBookmarkRecord.research_revision_id,
                )
                .where(ResearchRevisionRecord.research_record_id == record_id)
            )
        with self._database.session_scope() as session:
            return {identifier for identifier in session.scalars(statement) if identifier}

    def bookmark_note(self, record_type: HistoryRecordType | str, revision_id: str) -> str | None:
        kind = self._record_type(record_type)
        target = (
            RevisionBookmarkRecord.script_revision_id
            if kind is HistoryRecordType.SCRIPT
            else RevisionBookmarkRecord.research_revision_id
        )
        with self._database.session_scope() as session:
            return session.scalar(select(RevisionBookmarkRecord.note).where(target == revision_id))

    def list_annotations(
        self,
        record_type: HistoryRecordType | str,
        revision_id: str,
        *,
        query: str = "",
    ) -> list[RevisionAnnotationRecord]:
        kind = self._record_type(record_type)
        target = (
            RevisionAnnotationRecord.script_revision_id
            if kind is HistoryRecordType.SCRIPT
            else RevisionAnnotationRecord.research_revision_id
        )
        statement = select(RevisionAnnotationRecord).where(target == revision_id)
        if query.strip():
            statement = statement.where(
                RevisionAnnotationRecord.title.contains(query.strip(), autoescape=True)
                | RevisionAnnotationRecord.body.contains(query.strip(), autoescape=True)
            )
        with self._database.session_scope() as session:
            return list(
                session.scalars(statement.order_by(RevisionAnnotationRecord.modified_at.desc()))
            )

    def create_annotation(
        self,
        record_type: HistoryRecordType | str,
        record_id: str,
        revision_id: str,
        *,
        title: str,
        body: str,
        author_label: str | None = None,
    ) -> RevisionAnnotationRecord:
        kind = self._record_type(record_type)
        clean_title = " ".join(title.split())
        if not clean_title or len(clean_title) > 200:
            raise ValueError("Annotation title must contain 1 to 200 characters.")
        if not body.strip() or len(body) > 100_000:
            raise ValueError("Annotation body must contain 1 to 100,000 characters.")
        with self._database.session_scope() as session:
            revision, target, owner_id = self._get_revision_by_id(
                session, kind, record_id, revision_id
            )
            annotation = RevisionAnnotationRecord(
                id=str(uuid4()),
                script_revision_id=(revision.id if kind is HistoryRecordType.SCRIPT else None),
                research_revision_id=(revision.id if kind is HistoryRecordType.RESEARCH else None),
                title=clean_title,
                body=body.strip(),
                author_label=author_label.strip() if author_label else None,
            )
            session.add(annotation)
            self._audit(
                session,
                "annotation-created",
                kind,
                owner_id,
                revision_id=revision_id,
                annotation_id=annotation.id,
            )
            session.flush()
            return annotation

    def update_annotation(
        self,
        annotation_id: str,
        *,
        title: str,
        body: str,
        author_label: str | None = None,
    ) -> RevisionAnnotationRecord:
        clean_title = " ".join(title.split())
        if not clean_title or len(clean_title) > 200:
            raise ValueError("Annotation title must contain 1 to 200 characters.")
        if not body.strip() or len(body) > 100_000:
            raise ValueError("Annotation body must contain 1 to 100,000 characters.")
        with self._database.session_scope() as session:
            annotation = session.get(RevisionAnnotationRecord, annotation_id)
            if annotation is None:
                raise ValueError("The annotation no longer exists.")
            kind = (
                HistoryRecordType.SCRIPT
                if annotation.script_revision_id
                else HistoryRecordType.RESEARCH
            )
            revision_id = annotation.script_revision_id or annotation.research_revision_id
            if revision_id is None:
                raise ValueError("The annotation revision is missing.")
            _, owner_id = self._revision_owner(session, kind, revision_id)
            annotation.title = clean_title
            annotation.body = body.strip()
            annotation.author_label = author_label.strip() if author_label else None
            annotation.modified_at = utc_now()
            self._audit(
                session,
                "annotation-modified",
                kind,
                owner_id,
                revision_id=revision_id,
                annotation_id=annotation.id,
            )
            return annotation

    def delete_annotation(self, annotation_id: str) -> None:
        with self._database.session_scope() as session:
            annotation = session.get(RevisionAnnotationRecord, annotation_id)
            if annotation is None:
                return
            kind = (
                HistoryRecordType.SCRIPT
                if annotation.script_revision_id
                else HistoryRecordType.RESEARCH
            )
            revision_id = annotation.script_revision_id or annotation.research_revision_id
            if revision_id is not None:
                _, owner_id = self._revision_owner(session, kind, revision_id)
                self._audit(
                    session,
                    "annotation-deleted",
                    kind,
                    owner_id,
                    revision_id=revision_id,
                    annotation_id=annotation.id,
                )
            session.delete(annotation)

    def restore_research_revision(self, record_id: str, revision_number: int) -> ResearchRecord:
        with self._database.session_scope() as session:
            record = session.get(ResearchRecord, record_id)
            revision = session.scalar(
                select(ResearchRevisionRecord).where(
                    ResearchRevisionRecord.research_record_id == record_id,
                    ResearchRevisionRecord.revision_number == revision_number,
                )
            )
            if record is None or revision is None:
                raise ValueError("Research record or requested revision was not found.")
            from scarab.services.catalog import (
                CatalogService,
                _create_research_revision,
                _json_text,
                _research_metadata,
            )

            old = json.loads(_json_text(_research_metadata(record)))
            metadata = json.loads(revision.metadata_snapshot)
            if not isinstance(metadata, dict):
                raise ValueError("Historical research metadata must be a JSON object.")
            for key in old:
                if key in {"risk_level", "review_status"}:
                    continue
                if key not in metadata:
                    raise ValueError("Historical research metadata is incomplete.")
                value = metadata[key]
                if key in {"reference_urls", "attack_ids"}:
                    value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                setattr(record, key, value)
            new = _research_metadata(record)
            if old == new:
                return record
            record.current_revision += 1
            record.modified_at = utc_now()
            restored = _create_research_revision(
                session,
                record,
                f"Restored from revision {revision_number}",
                reason=RevisionReason.RESTORATION,
                restoration_source_id=revision.id,
            )
            CatalogService._index_research(session, record)
            self._audit(
                session,
                "research-revision-restored",
                HistoryRecordType.RESEARCH,
                record_id,
                revision_id=restored.id,
                source_revision=revision_number,
            )
            session.flush()
            return record

    def timeline(
        self,
        record_type: HistoryRecordType | str,
        record_id: str,
        *,
        event_types: set[str] | None = None,
        start: date | datetime | None = None,
        end: date | datetime | None = None,
    ) -> list[TimelineEntry]:
        kind = self._record_type(record_type)
        if kind is HistoryRecordType.SCRIPT:
            owner_column = ScriptRevisionRecord.script_id
            revision_select = select(
                ScriptRevisionRecord.id,
                ScriptRevisionRecord.revision_number,
                ScriptRevisionRecord.change_summary,
                ScriptRevisionRecord.created_at,
            ).where(owner_column == record_id)
            annotation_revision = RevisionAnnotationRecord.script_revision_id
        else:
            owner_column = ResearchRevisionRecord.research_record_id
            revision_select = select(
                ResearchRevisionRecord.id,
                ResearchRevisionRecord.revision_number,
                ResearchRevisionRecord.change_summary,
                ResearchRevisionRecord.created_at,
            ).where(owner_column == record_id)
            annotation_revision = RevisionAnnotationRecord.research_revision_id
        with self._database.session_scope() as session:
            entries = [
                TimelineEntry(
                    event_id=f"revision:{row.id}",
                    event_type="revision-created",
                    summary=f"Revision {row.revision_number}: {row.change_summary}",
                    created_at=self._as_utc(row.created_at),
                    revision_id=row.id,
                )
                for row in session.execute(revision_select)
            ]
            checkpoints = session.scalars(
                select(HistoryCheckpointRecord).where(
                    HistoryCheckpointRecord.record_type == kind.value,
                    (
                        HistoryCheckpointRecord.script_id == record_id
                        if kind is HistoryRecordType.SCRIPT
                        else HistoryCheckpointRecord.research_record_id == record_id
                    ),
                )
            )
            entries.extend(
                TimelineEntry(
                    event_id=f"checkpoint:{checkpoint.id}",
                    event_type="checkpoint-created",
                    summary=f"Checkpoint: {checkpoint.name}",
                    created_at=self._as_utc(checkpoint.created_at),
                    revision_id=(checkpoint.script_revision_id or checkpoint.research_revision_id),
                )
                for checkpoint in checkpoints
            )
            annotations = session.scalars(
                select(RevisionAnnotationRecord).where(
                    annotation_revision.in_(
                        select(
                            ScriptRevisionRecord.id
                            if kind is HistoryRecordType.SCRIPT
                            else ResearchRevisionRecord.id
                        ).where(owner_column == record_id)
                    )
                )
            )
            entries.extend(
                TimelineEntry(
                    event_id=f"annotation:{annotation.id}",
                    event_type="annotation-created",
                    summary=f"Annotation: {annotation.title}",
                    created_at=self._as_utc(annotation.created_at),
                    revision_id=(annotation.script_revision_id or annotation.research_revision_id),
                )
                for annotation in annotations
            )
            events = session.scalars(
                select(AuditEvent)
                .where(AuditEvent.record_id == record_id)
                .order_by(AuditEvent.created_at.desc())
            )
            entries.extend(
                TimelineEntry(
                    event_id=f"audit:{event.id}",
                    event_type=event.event_type,
                    summary=self._event_summary(event),
                    created_at=self._as_utc(event.created_at),
                    revision_id=event.revision_id,
                    audit_event_id=event.id,
                )
                for event in events
                if event.event_type not in {"revision-created", "research-revision-created"}
            )
        if event_types:
            entries = [entry for entry in entries if entry.event_type in event_types]
        if start is not None:
            start_at = (
                datetime.combine(start, datetime.min.time(), tzinfo=UTC)
                if isinstance(start, date) and not isinstance(start, datetime)
                else self._as_utc(start)
            )
            entries = [entry for entry in entries if self._as_utc(entry.created_at) >= start_at]
        if end is not None:
            end_at = (
                datetime.combine(end, datetime.max.time(), tzinfo=UTC)
                if isinstance(end, date) and not isinstance(end, datetime)
                else self._as_utc(end)
            )
            entries = [entry for entry in entries if self._as_utc(entry.created_at) <= end_at]
        return sorted(entries, key=lambda entry: (entry.created_at, entry.event_id), reverse=True)

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)

    @staticmethod
    def _event_summary(event: AuditEvent) -> str:
        try:
            details = json.loads(event.details)
        except json.JSONDecodeError:
            return event.event_type.replace("-", " ").capitalize()
        summary = details.get("change_summary")
        if isinstance(summary, str) and summary:
            return summary
        fields = details.get("fields")
        if isinstance(fields, list) and all(isinstance(item, str) for item in fields):
            return f"{event.event_type.replace('-', ' ').capitalize()}: {', '.join(fields)}"
        return event.event_type.replace("-", " ").capitalize()

    @staticmethod
    def _get_revision_by_id(
        session: Session,
        kind: HistoryRecordType,
        record_id: str,
        revision_id: str,
    ) -> tuple[
        ScriptRevisionRecord | ResearchRevisionRecord,
        object,
        str,
    ]:
        if kind is HistoryRecordType.SCRIPT:
            revision = session.scalar(
                select(ScriptRevisionRecord).where(
                    ScriptRevisionRecord.id == revision_id,
                    ScriptRevisionRecord.script_id == record_id,
                )
            )
            target = RevisionTitleRecord.script_revision_id
        else:
            revision = session.scalar(
                select(ResearchRevisionRecord).where(
                    ResearchRevisionRecord.id == revision_id,
                    ResearchRevisionRecord.research_record_id == record_id,
                )
            )
            target = RevisionTitleRecord.research_revision_id
        if revision is None:
            raise ValueError("The requested revision does not belong to this record.")
        return revision, target, record_id

    @staticmethod
    def _revision_owner(
        session: Session, kind: HistoryRecordType, revision_id: str
    ) -> tuple[ScriptRevisionRecord | ResearchRevisionRecord, str]:
        model = ScriptRevisionRecord if kind is HistoryRecordType.SCRIPT else ResearchRevisionRecord
        revision = session.get(model, revision_id)
        if revision is None:
            raise ValueError("The referenced revision no longer exists.")
        owner_id = (
            revision.script_id if kind is HistoryRecordType.SCRIPT else revision.research_record_id
        )
        return revision, owner_id

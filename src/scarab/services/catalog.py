"""Transactional catalog operations and documentation-only research records."""

from __future__ import annotations

import difflib
import hashlib
import json
import logging
import re
import unicodedata
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, time
from urllib.parse import urlsplit
from uuid import uuid4

from sqlalchemy import Select, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, selectinload

from scarab.database.manager import DatabaseManager
from scarab.models.catalog import (
    ReviewStatus,
    ScriptDraftRecord,
    ScriptRecord,
    ScriptRevisionRecord,
    TagRecord,
)
from scarab.models.chronicle import RevisionReason
from scarab.models.classifications import CategoryId, RiskLevel
from scarab.models.entities import AuditEvent, CategoryRecord, utc_now
from scarab.models.research import ResearchRecord, ResearchRevisionRecord

LOGGER = logging.getLogger(__name__)
MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_DOCUMENT_BYTES = 512 * 1024
DEFAULT_RESEARCH_RESTRICTIONS = (
    "Documentation only. No executable source, deployment, or automatic execution."
)
_ATTACK_ID = re.compile(r"^T\d{4}(?:\.\d{3})?$")
_QUERY_PART = re.compile(r'"([^"]+)"|(\S+)')


class CatalogError(Exception):
    """Base error for a rejected or unavailable catalog operation."""


class RecordNotFoundError(CatalogError):
    """The requested catalog record does not exist."""


class ScriptPolicyError(CatalogError):
    """An operation violates the separation between scripts and research records."""


class DuplicateTagError(CatalogError):
    """A tag with the same normalized name already exists."""


class RevisionConflictError(CatalogError):
    """A draft was based on an older committed revision."""


class CategoryInUseError(CatalogError):
    """A category cannot be removed while it is assigned to records."""


class ProtectedCategoryError(CatalogError):
    """A system-defined category cannot be deleted."""


def _normalize_name(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _query_terms(query: str) -> list[str]:
    return [phrase or token for phrase, token in _QUERY_PART.findall(query.strip())]


def _fts_expression(query: str) -> str:
    return " AND ".join('"' + term.replace('"', '""') + '"' for term in _query_terms(query))


def _json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _review_value(value: ReviewStatus | str) -> str:
    try:
        return ReviewStatus(value).value
    except ValueError as error:
        raise ValueError(f"Unknown review status: {value}") from error


def _risk_value(value: int | RiskLevel | None) -> int | None:
    if value is None:
        return None
    try:
        return int(RiskLevel(value))
    except ValueError as error:
        raise ValueError(f"Unknown risk classification: {value}") from error


def _validate_text_size(value: str, label: str, limit: int) -> None:
    if len(value.encode("utf-8")) > limit:
        raise ValueError(f"{label} exceeds the {limit}-byte limit.")


def _validated_string_list(values: Sequence[str], label: str) -> list[str]:
    if not all(isinstance(value, str) and value.strip() for value in values):
        raise ValueError(f"{label} must contain non-empty text values.")
    return list(dict.fromkeys(value.strip() for value in values))


def _script_metadata(script: ScriptRecord) -> dict[str, object]:
    return {
        "name": script.name,
        "description": script.description,
        "category_id": script.category_id,
        "category_name": script.category.name,
        "platform": script.platform,
        "language": script.language,
        "risk_level": script.risk_level,
        "review_status": script.review_status,
        "is_favorite": script.is_favorite,
        "author": script.author,
        "notes": script.notes,
        "supported_boards": json.loads(script.supported_boards),
        "required_libraries": json.loads(script.required_libraries),
        "expected_behavior": script.expected_behavior,
        "tag_ids": sorted(tag.id for tag in script.tags),
        "tags": sorted(tag.normalized_name for tag in script.tags),
    }


def _search_content(script: ScriptRecord) -> str:
    values = [
        script.name,
        script.description,
        script.platform,
        script.language,
        script.notes,
        script.source_text,
        script.category.name,
        *(tag.name for tag in script.tags),
    ]
    return "\n".join(values).casefold()


def _research_metadata(record: ResearchRecord) -> dict[str, object]:
    return {
        "title": record.title,
        "description": record.description,
        "observed_behavior": record.observed_behavior,
        "risk_level": record.risk_level,
        "reference_urls": json.loads(record.reference_urls),
        "attack_ids": json.loads(record.attack_ids),
        "defensive_observations": record.defensive_observations,
        "detection_considerations": record.detection_considerations,
        "mitigation_notes": record.mitigation_notes,
        "review_status": record.review_status,
        "research_restrictions": record.research_restrictions,
    }


def _create_research_revision(
    session: Session,
    record: ResearchRecord,
    summary: str,
    *,
    reason: RevisionReason,
    restoration_source_id: str | None = None,
) -> ResearchRevisionRecord:
    number = record.current_revision
    previous_id = (
        session.scalar(
            select(ResearchRevisionRecord.id).where(
                ResearchRevisionRecord.research_record_id == record.id,
                ResearchRevisionRecord.revision_number == number - 1,
            )
        )
        if number > 1
        else None
    )
    snapshot = _json_text(_research_metadata(record))
    revision = ResearchRevisionRecord(
        research_record_id=record.id,
        revision_number=number,
        previous_revision_id=previous_id,
        creation_reason=reason.value,
        restoration_source_id=restoration_source_id,
        metadata_snapshot=snapshot,
        metadata_checksum=hashlib.sha256(snapshot.encode("utf-8")).hexdigest(),
        change_summary=summary[:500],
    )
    session.add(revision)
    session.flush()
    session.add(
        AuditEvent(
            event_type="research-revision-created",
            event_category="Revision",
            action="research-revision-created",
            record_id=record.id,
            revision_id=revision.id,
            severity="info",
            result="success",
            details=_json_text(
                {
                    "record_id": record.id,
                    "revision_number": number,
                    "change_summary": summary[:500],
                }
            ),
        )
    )
    return revision


class CatalogService:
    """Owns transactional record, category, tag, revision, and draft operations."""

    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    @staticmethod
    def _script_query() -> Select[tuple[ScriptRecord]]:
        return select(ScriptRecord).options(
            selectinload(ScriptRecord.tags),
            selectinload(ScriptRecord.revisions),
        )

    @staticmethod
    def _record_event(
        session: Session, event_type: str, record_id: str, **metadata: object
    ) -> None:
        details = {"record_id": record_id, **metadata}
        category = (
            "Documentation"
            if event_type.startswith("research-")
            else "Revision"
            if "revision" in event_type
            else "Classification"
            if "classification" in event_type
            else "Review"
            if "review" in event_type
            else "Recovery"
            if "draft" in event_type
            else "Import"
            if "import" in event_type
            else "Export"
            if "export" in event_type
            else "Checkpoint"
            if "checkpoint" in event_type
            else "Bookmark"
            if "bookmark" in event_type
            else "Annotation"
            if "annotation" in event_type
            else "Repository"
        )
        session.add(
            AuditEvent(
                event_type=event_type,
                event_category=category,
                action=event_type,
                record_id=record_id,
                revision_id=(str(metadata["revision_id"]) if metadata.get("revision_id") else None),
                severity="info",
                result="success",
                details=_json_text(details),
            )
        )

    @staticmethod
    def _category(session: Session, category_id: str) -> CategoryRecord:
        category = session.get(CategoryRecord, category_id)
        if category is None:
            raise ValueError(f"Unknown category: {category_id}")
        if category.restricted:
            raise ScriptPolicyError(
                "Restricted research categories cannot be assigned to executable script records."
            )
        return category

    @staticmethod
    def _validate_risk(risk_level: int | None) -> None:
        if risk_level == int(RiskLevel.PURE_MALICE):
            raise ScriptPolicyError(
                "Level 5 is documentation-only; create a restricted research record instead."
            )

    @staticmethod
    def _create_revision(
        session: Session,
        script: ScriptRecord,
        summary: str,
        *,
        reason: RevisionReason = RevisionReason.MANUAL_SAVE,
        restoration_source_id: str | None = None,
    ) -> ScriptRevisionRecord:
        revision_number = script.current_revision
        previous_revision_id = (
            session.scalar(
                select(ScriptRevisionRecord.id).where(
                    ScriptRevisionRecord.script_id == script.id,
                    ScriptRevisionRecord.revision_number == revision_number - 1,
                )
            )
            if revision_number > 1
            else None
        )
        metadata_snapshot = _json_text(_script_metadata(script))
        revision = ScriptRevisionRecord(
            id=str(uuid4()),
            script_id=script.id,
            revision_number=revision_number,
            previous_revision_id=previous_revision_id,
            author_label=script.author,
            creation_reason=reason.value,
            restoration_source_id=restoration_source_id,
            source_snapshot=script.source_text,
            metadata_snapshot=metadata_snapshot,
            change_summary=summary[:500],
            content_checksum=hashlib.sha256(script.source_text.encode("utf-8")).hexdigest(),
            metadata_checksum=hashlib.sha256(metadata_snapshot.encode("utf-8")).hexdigest(),
        )
        session.add(revision)
        session.add(
            AuditEvent(
                event_type="revision-created",
                event_category="Revision",
                action="revision-created",
                record_id=script.id,
                revision_id=revision.id,
                severity="info",
                result="success",
                details=_json_text(
                    {
                        "record_id": script.id,
                        "revision_number": revision_number,
                        "change_summary": summary[:500],
                    }
                ),
            )
        )
        script.is_draft = False
        return revision

    @staticmethod
    def _fts_exists(session: Session, table_name: str) -> bool:
        return (
            session.execute(
                text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:name"),
                {"name": table_name},
            ).first()
            is not None
        )

    @classmethod
    def _index_script(cls, session: Session, script: ScriptRecord) -> None:
        if not cls._fts_exists(session, "script_search"):
            return
        session.execute(
            text("DELETE FROM script_search WHERE record_id=:record_id"),
            {"record_id": script.id},
        )
        if script.deleted_at is not None:
            return
        session.execute(
            text(
                "INSERT INTO script_search "
                "(record_id, name, description, tags, category, platform, notes, source_text) "
                "VALUES (:record_id, :name, :description, :tags, :category, :platform, "
                ":notes, :source_text)"
            ),
            cls.script_search_values(script),
        )

    @staticmethod
    def script_search_values(script: ScriptRecord) -> dict[str, str]:
        return {
            "record_id": script.id,
            "name": script.name,
            "description": script.description,
            "tags": " ".join(tag.name for tag in script.tags),
            "category": script.category.name,
            "platform": f"{script.platform} {script.language}",
            "notes": script.notes,
            "source_text": script.source_text,
        }

    @classmethod
    def _index_research(cls, session: Session, record: ResearchRecord) -> None:
        if not cls._fts_exists(session, "research_search"):
            return
        session.execute(
            text("DELETE FROM research_search WHERE record_id=:record_id"),
            {"record_id": record.id},
        )
        session.execute(
            text(
                "INSERT INTO research_search "
                "(record_id, title, description, observed_behavior, attack_ids, "
                "reference_urls, defensive_observations, detection_considerations, "
                "mitigation_notes, research_restrictions) "
                "VALUES (:record_id, :title, :description, :observed_behavior, :attack_ids, "
                ":reference_urls, :defensive_observations, :detection_considerations, "
                ":mitigation_notes, :research_restrictions)"
            ),
            cls.research_search_values(record),
        )

    @staticmethod
    def research_search_values(record: ResearchRecord) -> dict[str, str]:
        return {
            "record_id": record.id,
            "title": record.title,
            "description": record.description,
            "observed_behavior": record.observed_behavior,
            "attack_ids": " ".join(json.loads(record.attack_ids)),
            "reference_urls": " ".join(json.loads(record.reference_urls)),
            "defensive_observations": record.defensive_observations,
            "detection_considerations": record.detection_considerations,
            "mitigation_notes": record.mitigation_notes,
            "research_restrictions": record.research_restrictions,
        }

    @staticmethod
    def _fts_ids(session: Session, table_name: str, query: str) -> set[str] | None:
        exists = session.execute(
            text("SELECT 1 FROM sqlite_master WHERE type='table' AND name=:name"),
            {"name": table_name},
        ).first()
        if exists is None:
            return None
        try:
            rows = session.execute(
                text(f"SELECT record_id FROM {table_name} WHERE {table_name} MATCH :query"),
                {"query": _fts_expression(query)},
            )
        except OperationalError:
            LOGGER.warning(
                "FTS5 query failed for %s; using the safe substring fallback.", table_name
            )
            return None
        return {str(row[0]) for row in rows}

    def create_script(
        self,
        *,
        name: str,
        description: str = "",
        category_id: str = CategoryId.TEMPLATES.value,
        platform: str = "Any",
        language: str = "Arduino C++",
        source_text: str = "",
        risk_level: int | RiskLevel | None = None,
        review_status: ReviewStatus | str = ReviewStatus.UNREVIEWED,
        author: str | None = None,
        notes: str = "",
        supported_boards: Sequence[str] = (),
        required_libraries: Sequence[str] = (),
        expected_behavior: str = "",
        tags: Iterable[str] = (),
        change_summary: str = "Initial save",
        creation_reason: RevisionReason = RevisionReason.INITIAL,
    ) -> ScriptRecord:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Script name is required.")
        _validate_text_size(source_text, "Source", MAX_SOURCE_BYTES)
        _validate_text_size(expected_behavior, "Expected behavior", MAX_DOCUMENT_BYTES)
        boards = _validated_string_list(supported_boards, "Supported boards")
        libraries = _validated_string_list(required_libraries, "Required libraries")
        normalized_risk = _risk_value(risk_level)
        self._validate_risk(normalized_risk)
        status = _review_value(review_status)
        if status == ReviewStatus.ARCHIVED.value:
            raise ValueError("Create an active record, then archive it explicitly.")
        identifier = str(uuid4())
        with self._database.session_scope() as session:
            self._category(session, category_id)
            script = ScriptRecord(
                id=identifier,
                name=clean_name,
                description=description.strip(),
                category_id=category_id,
                platform=platform.strip() or "Any",
                language=language.strip() or "Arduino C++",
                source_text=source_text,
                supported_boards=_json_text(boards),
                required_libraries=_json_text(libraries),
                expected_behavior=expected_behavior.strip(),
                risk_level=normalized_risk,
                review_status=status,
                author=author.strip() if author else None,
                notes=notes,
                current_revision=1,
            )
            session.add(script)
            session.flush()
            tag_ids = tuple(dict.fromkeys(tags))
            if tag_ids:
                tag_rows = list(session.scalars(select(TagRecord).where(TagRecord.id.in_(tag_ids))))
                if len(tag_rows) != len(tag_ids):
                    raise ValueError("One or more selected tags do not exist.")
                script.tags = tag_rows
            session.flush()
            self._create_revision(session, script, change_summary, reason=creation_reason)
            self._index_script(session, script)
            self._record_event(session, "record-created", identifier, fields=["metadata", "source"])
            session.flush()
            return script

    def get_script(self, identifier: str) -> ScriptRecord | None:
        with self._database.session_scope() as session:
            return session.scalar(self._script_query().where(ScriptRecord.id == identifier))

    def update_script(
        self,
        identifier: str,
        *,
        name: str,
        description: str,
        category_id: str,
        platform: str,
        language: str,
        source_text: str,
        risk_level: int | RiskLevel | None,
        review_status: ReviewStatus | str,
        notes: str,
        author: str | None,
        change_summary: str = "Updated record",
        tag_ids: Iterable[str] | None = None,
        is_favorite: bool | None = None,
        supported_boards: Sequence[str] | None = None,
        required_libraries: Sequence[str] | None = None,
        expected_behavior: str | None = None,
    ) -> ScriptRecord:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Script name is required.")
        _validate_text_size(source_text, "Source", MAX_SOURCE_BYTES)
        if expected_behavior is not None:
            _validate_text_size(expected_behavior, "Expected behavior", MAX_DOCUMENT_BYTES)
        normalized_risk = _risk_value(risk_level)
        self._validate_risk(normalized_risk)
        status = _review_value(review_status)
        if status == ReviewStatus.ARCHIVED.value:
            raise ValueError("Use archive_script to change the archive state.")
        with self._database.session_scope() as session:
            script = session.scalar(self._script_query().where(ScriptRecord.id == identifier))
            if script is None:
                raise RecordNotFoundError(f"Script record {identifier} was not found.")
            if script.deleted_at is not None:
                raise ScriptPolicyError("Restore a trashed record before editing it.")
            if script.is_archived:
                raise ScriptPolicyError("Unarchive a record before editing it.")
            self._category(session, category_id)
            old_review = script.review_status
            old_category = script.category_id
            old_risk = script.risk_level
            old_tag_ids = {tag.id for tag in script.tags}
            old_metadata = _json_text(_script_metadata(script))
            old_source = script.source_text
            script.name = clean_name
            script.description = description.strip()
            script.category_id = category_id
            script.platform = platform.strip() or "Any"
            script.language = language.strip() or "Arduino C++"
            script.source_text = source_text
            if supported_boards is not None:
                script.supported_boards = _json_text(
                    _validated_string_list(supported_boards, "Supported boards")
                )
            if required_libraries is not None:
                script.required_libraries = _json_text(
                    _validated_string_list(required_libraries, "Required libraries")
                )
            if expected_behavior is not None:
                script.expected_behavior = expected_behavior.strip()
            script.risk_level = normalized_risk
            script.review_status = status
            script.notes = notes
            script.author = author.strip() if author else None
            if tag_ids is not None:
                unique_ids = tuple(dict.fromkeys(tag_ids))
                tags = list(session.scalars(select(TagRecord).where(TagRecord.id.in_(unique_ids))))
                if len(tags) != len(unique_ids):
                    raise ValueError("One or more selected tags do not exist.")
                script.tags = tags
            if is_favorite is not None:
                script.is_favorite = is_favorite
            script.modified_at = utc_now()
            session.flush()
            new_metadata = _json_text(_script_metadata(script))
            if old_source != source_text or old_metadata != new_metadata:
                script.current_revision += 1
                self._create_revision(
                    session,
                    script,
                    change_summary,
                    reason=(
                        RevisionReason.MANUAL_SAVE
                        if old_source != source_text
                        else RevisionReason.METADATA_UPDATE
                    ),
                )
            self._index_script(session, script)
            changed_fields = [
                field
                for field, before, after in (
                    ("source", old_source, source_text),
                    ("metadata", old_metadata, new_metadata),
                )
                if before != after
            ]
            if changed_fields:
                self._record_event(session, "record-modified", identifier, fields=changed_fields)
            if old_review != status:
                self._record_event(
                    session,
                    "review-status-changed",
                    identifier,
                    from_status=old_review,
                    to_status=status,
                )
            if old_category != category_id:
                self._record_event(
                    session,
                    "category-changed",
                    identifier,
                    from_category=old_category,
                    to_category=category_id,
                )
            new_tag_ids = {tag.id for tag in script.tags}
            if old_tag_ids != new_tag_ids:
                self._record_event(
                    session,
                    "record-tags-changed",
                    identifier,
                    added=sorted(new_tag_ids - old_tag_ids),
                    removed=sorted(old_tag_ids - new_tag_ids),
                )
            if old_risk != normalized_risk:
                self._record_event(
                    session,
                    "classification-changed",
                    identifier,
                    from_classification=old_risk,
                    to_classification=normalized_risk,
                )
            if old_metadata != new_metadata:
                old_favorite = json.loads(old_metadata)["is_favorite"]
                if old_favorite != script.is_favorite:
                    self._record_event(
                        session,
                        "record-favorited" if script.is_favorite else "record-unfavorited",
                        identifier,
                    )
            session.flush()
            return script

    def duplicate_script(self, identifier: str, name: str | None = None) -> ScriptRecord:
        with self._database.session_scope() as session:
            source = session.scalar(self._script_query().where(ScriptRecord.id == identifier))
            if source is None or source.deleted_at is not None:
                raise RecordNotFoundError(f"Script record {identifier} was not found.")
            if source.is_archived or source.risk_level == int(RiskLevel.PURE_MALICE):
                raise ScriptPolicyError("Archived or restricted records cannot be duplicated.")
            duplicate = ScriptRecord(
                id=str(uuid4()),
                name=(name or f"{source.name} copy").strip(),
                description=source.description,
                category_id=source.category_id,
                platform=source.platform,
                language=source.language,
                source_text=source.source_text,
                supported_boards=source.supported_boards,
                required_libraries=source.required_libraries,
                expected_behavior=source.expected_behavior,
                risk_level=source.risk_level,
                review_status=ReviewStatus.UNREVIEWED.value,
                is_favorite=False,
                current_revision=1,
                author=source.author,
                notes=source.notes,
                tags=list(source.tags),
            )
            if not duplicate.name:
                raise ValueError("Duplicate record name is required.")
            session.add(duplicate)
            session.flush()
            self._create_revision(
                session,
                duplicate,
                f"Duplicated from {source.id}",
                reason=RevisionReason.INITIAL,
            )
            self._index_script(session, duplicate)
            self._record_event(session, "record-duplicated", duplicate.id, source_id=source.id)
            session.flush()
            return duplicate

    def favorite_script(self, identifier: str, favorite: bool) -> None:
        with self._database.session_scope() as session:
            script = session.get(ScriptRecord, identifier)
            if script is None or script.deleted_at is not None:
                raise RecordNotFoundError(f"Script record {identifier} was not found.")
            script.is_favorite = favorite
            script.modified_at = utc_now()
            self._record_event(
                session,
                "record-favorited" if favorite else "record-unfavorited",
                identifier,
            )

    def mark_opened(self, identifier: str) -> None:
        with self._database.session_scope() as session:
            script = session.get(ScriptRecord, identifier)
            if script is None or script.deleted_at is not None:
                raise RecordNotFoundError(f"Script record {identifier} was not found.")
            script.last_opened_at = utc_now()

    def archive_script(self, identifier: str) -> None:
        with self._database.session_scope() as session:
            script = session.get(ScriptRecord, identifier)
            if script is None or script.deleted_at is not None:
                raise RecordNotFoundError(f"Script record {identifier} was not found.")
            if not script.is_archived:
                script.review_status_before_archive = script.review_status
                script.review_status = ReviewStatus.ARCHIVED.value
                script.is_archived = True
                script.modified_at = utc_now()
                self._record_event(session, "record-archived", identifier)

    def unarchive_script(self, identifier: str) -> None:
        with self._database.session_scope() as session:
            script = session.get(ScriptRecord, identifier)
            if script is None or script.deleted_at is not None:
                raise RecordNotFoundError(f"Script record {identifier} was not found.")
            if script.is_archived:
                script.is_archived = False
                script.review_status = (
                    script.review_status_before_archive or ReviewStatus.UNREVIEWED.value
                )
                script.review_status_before_archive = None
                script.modified_at = utc_now()
                self._record_event(session, "record-unarchived", identifier)

    def soft_delete_script(self, identifier: str) -> None:
        with self._database.session_scope() as session:
            script = session.scalar(self._script_query().where(ScriptRecord.id == identifier))
            if script is None:
                raise RecordNotFoundError(f"Script record {identifier} was not found.")
            if script.deleted_at is None:
                script.deleted_at = utc_now()
                script.modified_at = utc_now()
                self._record_event(session, "record-deleted", identifier)
                self._index_script(session, script)

    def restore_script(self, identifier: str) -> None:
        with self._database.session_scope() as session:
            script = session.scalar(self._script_query().where(ScriptRecord.id == identifier))
            if script is None:
                raise RecordNotFoundError(f"Script record {identifier} was not found.")
            if script.deleted_at is not None:
                script.deleted_at = None
                script.modified_at = utc_now()
                self._index_script(session, script)
                self._record_event(session, "record-restored", identifier)

    def permanently_delete_script(self, identifier: str) -> None:
        with self._database.session_scope() as session:
            script = session.get(ScriptRecord, identifier)
            if script is None:
                return
            if script.deleted_at is None:
                raise ScriptPolicyError("Move a record to Trash before permanently deleting it.")
            if self._fts_exists(session, "script_search"):
                session.execute(
                    text("DELETE FROM script_search WHERE record_id=:record_id"),
                    {"record_id": identifier},
                )
            self._record_event(session, "record-permanently-deleted", identifier)
            session.delete(script)

    def assign_tags(self, identifier: str, tag_ids: Iterable[str]) -> None:
        unique_ids = tuple(dict.fromkeys(tag_ids))
        with self._database.session_scope() as session:
            script = session.scalar(self._script_query().where(ScriptRecord.id == identifier))
            if script is None or script.deleted_at is not None:
                raise RecordNotFoundError(f"Script record {identifier} was not found.")
            tags = list(session.scalars(select(TagRecord).where(TagRecord.id.in_(unique_ids))))
            if len(tags) != len(unique_ids):
                raise ValueError("One or more selected tags do not exist.")
            if {tag.id for tag in script.tags} != set(unique_ids):
                script.tags = tags
                script.modified_at = utc_now()
                script.current_revision += 1
                self._create_revision(
                    session, script, "Updated tags", reason=RevisionReason.METADATA_UPDATE
                )
                self._index_script(session, script)
                self._record_event(
                    session, "record-tags-changed", identifier, tag_ids=list(unique_ids)
                )

    def create_tag(
        self,
        name: str,
        *,
        description: str = "",
        color: str | None = None,
    ) -> TagRecord:
        clean_name = " ".join(name.split())
        normalized = _normalize_name(clean_name)
        if not normalized:
            raise ValueError("Tag name is required.")
        if len(clean_name) > 100:
            raise ValueError("Tag name must be 100 characters or fewer.")
        if color is not None and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("Tag color must be a #RRGGBB value.")
        try:
            with self._database.session_scope() as session:
                if session.scalar(
                    select(TagRecord.id).where(TagRecord.normalized_name == normalized)
                ):
                    raise DuplicateTagError(f"A tag named {clean_name!r} already exists.")
                tag = TagRecord(
                    id=str(uuid4()),
                    name=clean_name,
                    normalized_name=normalized,
                    description=description.strip(),
                    color=color.lower() if color else None,
                )
                session.add(tag)
                session.flush()
                self._record_event(session, "tag-created", tag.id, name=clean_name)
                return tag
        except IntegrityError as error:
            raise DuplicateTagError(f"A tag named {clean_name!r} already exists.") from error

    def rename_tag(self, identifier: str, name: str, *, description: str = "") -> TagRecord:
        clean_name = " ".join(name.split())
        normalized = _normalize_name(clean_name)
        if not normalized or len(clean_name) > 100:
            raise ValueError("Tag name must contain 1 to 100 characters.")
        try:
            with self._database.session_scope() as session:
                tag = session.get(TagRecord, identifier)
                if tag is None:
                    raise RecordNotFoundError(f"Tag {identifier} was not found.")
                duplicate = session.scalar(
                    select(TagRecord.id).where(
                        TagRecord.normalized_name == normalized, TagRecord.id != identifier
                    )
                )
                if duplicate:
                    raise DuplicateTagError(f"A tag named {clean_name!r} already exists.")
                tag.name = clean_name
                tag.normalized_name = normalized
                tag.description = description.strip()
                for script in tag.scripts:
                    self._index_script(session, script)
                    script.current_revision += 1
                    self._create_revision(
                        session,
                        script,
                        "Updated tag metadata",
                        reason=RevisionReason.METADATA_UPDATE,
                    )
                    self._record_event(session, "record-tags-changed", script.id, tag_id=identifier)
                self._record_event(session, "tag-renamed", identifier, name=clean_name)
                session.flush()
                return tag
        except IntegrityError as error:
            raise DuplicateTagError(f"A tag named {clean_name!r} already exists.") from error

    def delete_tag(self, identifier: str) -> None:
        with self._database.session_scope() as session:
            tag = session.get(TagRecord, identifier)
            if tag is None:
                return
            for script in list(tag.scripts):
                script.tags.remove(tag)
                script.modified_at = utc_now()
                script.current_revision += 1
                self._create_revision(
                    session, script, "Removed tag", reason=RevisionReason.METADATA_UPDATE
                )
                self._index_script(session, script)
                self._record_event(session, "record-tags-changed", script.id, tag_id=identifier)
            self._record_event(session, "tag-deleted", identifier, name=tag.name)
            session.delete(tag)

    def list_tags(self) -> list[TagRecord]:
        with self._database.session_scope() as session:
            return list(session.scalars(select(TagRecord).order_by(TagRecord.normalized_name)))

    def list_categories(self) -> list[CategoryRecord]:
        with self._database.session_scope() as session:
            return list(session.scalars(select(CategoryRecord).order_by(CategoryRecord.name)))

    def create_category(self, name: str, description: str = "") -> CategoryRecord:
        clean_name = " ".join(name.split())
        normalized = _normalize_name(clean_name)
        if not normalized or len(clean_name) > 100:
            raise ValueError("Category name must contain 1 to 100 characters.")
        with self._database.session_scope() as session:
            duplicate = session.scalar(
                select(CategoryRecord.identifier)
                .where(text("lower(categories.name) = :name"))
                .params(name=clean_name.casefold())
            )
            if duplicate is not None:
                raise ValueError(f"A category named {clean_name!r} already exists.")
            slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-") or "category"
            identifier = f"custom-{slug[:30]}-{uuid4().hex[:8]}"
            category = CategoryRecord(
                identifier=identifier,
                name=clean_name,
                description=description.strip(),
                restricted=False,
                system_defined=False,
            )
            session.add(category)
            session.flush()
            self._record_event(session, "category-created", identifier, name=clean_name)
            return category

    def rename_category(self, identifier: str, name: str, description: str) -> CategoryRecord:
        clean_name = " ".join(name.split())
        if not clean_name or len(clean_name) > 100:
            raise ValueError("Category name must contain 1 to 100 characters.")
        with self._database.session_scope() as session:
            category = session.get(CategoryRecord, identifier)
            if category is None:
                raise RecordNotFoundError(f"Category {identifier} was not found.")
            if category.restricted:
                raise ScriptPolicyError("The restricted research category cannot be edited.")
            duplicate = session.scalar(
                select(CategoryRecord.identifier)
                .where(
                    text("lower(categories.name) = :name"),
                    CategoryRecord.identifier != identifier,
                )
                .params(name=clean_name.casefold())
            )
            if duplicate:
                raise ValueError(f"A category named {clean_name!r} already exists.")
            category.name = clean_name
            category.description = description.strip()
            scripts = list(
                session.scalars(self._script_query().where(ScriptRecord.category_id == identifier))
            )
            for script in scripts:
                script.current_revision += 1
                self._create_revision(
                    session,
                    script,
                    "Updated category metadata",
                    reason=RevisionReason.METADATA_UPDATE,
                )
                self._index_script(session, script)
                self._record_event(session, "category-changed", script.id, category_id=identifier)
            self._record_event(session, "category-renamed", identifier, name=clean_name)
            return category

    def delete_category(self, identifier: str) -> None:
        with self._database.session_scope() as session:
            category = session.get(CategoryRecord, identifier)
            if category is None:
                return
            if category.system_defined:
                raise ProtectedCategoryError("System-defined categories cannot be deleted.")
            if session.scalar(
                select(ScriptRecord.id).where(ScriptRecord.category_id == identifier).limit(1)
            ):
                raise CategoryInUseError("Reassign records before deleting this category.")
            self._record_event(session, "category-deleted", identifier, name=category.name)
            session.delete(category)

    def list_scripts(
        self,
        *,
        query: str = "",
        category_id: str | None = None,
        platform: str | None = None,
        risk_level: int | RiskLevel | None = None,
        review_status: ReviewStatus | str | None = None,
        favorite: bool | None = None,
        tag_id: str | None = None,
        modified_after: date | datetime | None = None,
        modified_before: date | datetime | None = None,
        archived: bool = False,
        trash: bool = False,
        drafts_only: bool = False,
        sort_by: str = "modified_at",
        descending: bool = True,
    ) -> list[ScriptRecord]:
        if archived and trash:
            raise ValueError("Archived records and Trash are separate views.")
        if query.strip() and not _query_terms(query):
            return []
        sort_columns = {
            "name": ScriptRecord.name,
            "modified_at": ScriptRecord.modified_at,
            "created_at": ScriptRecord.created_at,
            "last_opened_at": ScriptRecord.last_opened_at,
            "current_revision": ScriptRecord.current_revision,
            "platform": ScriptRecord.platform,
        }
        try:
            sort_column = sort_columns[sort_by]
        except KeyError as error:
            raise ValueError(f"Unsupported sort field: {sort_by}") from error
        normalized_risk = _risk_value(risk_level)
        status = _review_value(review_status) if review_status is not None else None
        with self._database.session_scope() as session:
            statement = self._script_query()
            if trash:
                statement = statement.where(ScriptRecord.deleted_at.is_not(None))
            else:
                statement = statement.where(ScriptRecord.deleted_at.is_(None))
                statement = statement.where(ScriptRecord.is_archived.is_(archived))
            if drafts_only:
                statement = statement.where(ScriptRecord.is_draft.is_(True))
            if category_id is not None:
                statement = statement.where(ScriptRecord.category_id == category_id)
            if platform is not None:
                statement = statement.where(ScriptRecord.platform == platform)
            if normalized_risk is not None:
                statement = statement.where(ScriptRecord.risk_level == normalized_risk)
            if status is not None:
                statement = statement.where(ScriptRecord.review_status == status)
            if favorite is not None:
                statement = statement.where(ScriptRecord.is_favorite.is_(favorite))
            if tag_id is not None:
                statement = statement.where(ScriptRecord.tags.any(TagRecord.id == tag_id))
            if modified_after is not None:
                bound = (
                    datetime.combine(modified_after, time.min, tzinfo=UTC)
                    if isinstance(modified_after, date) and not isinstance(modified_after, datetime)
                    else modified_after
                )
                statement = statement.where(ScriptRecord.modified_at >= bound)
            if modified_before is not None:
                bound = (
                    datetime.combine(modified_before, time.max, tzinfo=UTC)
                    if isinstance(modified_before, date)
                    and not isinstance(modified_before, datetime)
                    else modified_before
                )
                statement = statement.where(ScriptRecord.modified_at <= bound)

            ids = self._fts_ids(session, "script_search", query) if query.strip() else None
            if query.strip() and ids is not None:
                if ids:
                    statement = statement.where(ScriptRecord.id.in_(ids))
                else:
                    return []
            statement = statement.order_by(
                sort_column.desc() if descending else sort_column.asc(), ScriptRecord.id
            )
            records = list(session.scalars(statement))
            if query.strip() and ids is None:
                terms = [term.casefold() for term in _query_terms(query)]
                records = [
                    record
                    for record in records
                    if all(term in _search_content(record) for term in terms)
                ]
            return records

    def list_revisions(self, identifier: str) -> list[ScriptRevisionRecord]:
        with self._database.session_scope() as session:
            return list(
                session.scalars(
                    select(ScriptRevisionRecord)
                    .where(ScriptRevisionRecord.script_id == identifier)
                    .order_by(ScriptRevisionRecord.revision_number)
                )
            )

    def compare_revisions(self, identifier: str, first: int, second: int) -> str:
        revisions = {
            item.revision_number: item
            for item in self.list_revisions(identifier)
            if item.revision_number in (first, second)
        }
        if first not in revisions or second not in revisions:
            raise RecordNotFoundError("One or both requested revisions were not found.")
        return "".join(
            difflib.unified_diff(
                revisions[first].source_snapshot.splitlines(keepends=True),
                revisions[second].source_snapshot.splitlines(keepends=True),
                fromfile=f"revision-{first}",
                tofile=f"revision-{second}",
            )
        )

    def restore_revision(
        self,
        identifier: str,
        revision_number: int,
        *,
        restore_metadata: bool = False,
    ) -> ScriptRecord:
        with self._database.session_scope() as session:
            script = session.scalar(self._script_query().where(ScriptRecord.id == identifier))
            revision = session.scalar(
                select(ScriptRevisionRecord).where(
                    ScriptRevisionRecord.script_id == identifier,
                    ScriptRevisionRecord.revision_number == revision_number,
                )
            )
            if script is None or revision is None:
                raise RecordNotFoundError("Script or requested revision was not found.")
            if script.risk_level == int(RiskLevel.PURE_MALICE):
                raise ScriptPolicyError(
                    "Restricted records cannot be restored as executable source."
                )
            if script.deleted_at is not None or script.is_archived:
                raise ScriptPolicyError(
                    "Restore or unarchive the record before restoring a revision."
                )
            old_metadata = _json_text(_script_metadata(script))
            if restore_metadata:
                metadata = json.loads(revision.metadata_snapshot)
                metadata["risk_level"] = script.risk_level
                metadata["review_status"] = script.review_status
                self._apply_draft_metadata(session, script, metadata)
            changed = script.source_text != revision.source_snapshot
            script.source_text = revision.source_snapshot
            changed = changed or old_metadata != _json_text(_script_metadata(script))
            if not changed:
                return script
            script.current_revision += 1
            script.modified_at = utc_now()
            restored = self._create_revision(
                session,
                script,
                f"Restored from revision {revision_number}",
                reason=RevisionReason.RESTORATION,
                restoration_source_id=revision.id,
            )
            self._index_script(session, script)
            self._record_event(
                session,
                "revision-restored",
                identifier,
                revision_id=restored.id,
                source_revision=revision_number,
                restored_metadata=restore_metadata,
            )
            session.flush()
            return script

    def save_draft(
        self,
        identifier: str,
        *,
        source_text: str,
        base_revision: int,
        metadata: dict[str, object] | None = None,
    ) -> ScriptDraftRecord:
        _validate_text_size(source_text, "Draft source", MAX_SOURCE_BYTES)
        with self._database.session_scope() as session:
            script = session.get(ScriptRecord, identifier)
            if script is None or script.deleted_at is not None:
                raise RecordNotFoundError(f"Script record {identifier} was not found.")
            if metadata is None:
                metadata = _script_metadata(script)
            draft = script.draft
            if draft is None:
                draft = ScriptDraftRecord(
                    id=str(uuid4()),
                    script_id=identifier,
                    source_text=source_text,
                    metadata_snapshot=_json_text(metadata or {}),
                    base_revision=base_revision,
                    recovery_status=(
                        "saved" if base_revision == script.current_revision else "conflict"
                    ),
                    last_autosaved_at=utc_now(),
                )
                session.add(draft)
            else:
                draft.source_text = source_text
                draft.metadata_snapshot = _json_text(metadata or {})
                draft.base_revision = base_revision
                draft.recovery_status = (
                    "saved" if base_revision == script.current_revision else "conflict"
                )
                draft.last_autosaved_at = utc_now()
            script.is_draft = True
            self._record_event(session, "draft-autosaved", identifier)
            session.flush()
            return draft

    def get_draft(self, identifier: str) -> ScriptDraftRecord | None:
        with self._database.session_scope() as session:
            return session.scalar(
                select(ScriptDraftRecord).where(ScriptDraftRecord.script_id == identifier)
            )

    def recover_draft(self, identifier: str) -> ScriptRecord:
        conflict = False
        with self._database.session_scope() as session:
            script = session.scalar(self._script_query().where(ScriptRecord.id == identifier))
            if script is None:
                raise RecordNotFoundError(f"Script record {identifier} was not found.")
            if script.deleted_at is not None or script.is_archived:
                raise ScriptPolicyError(
                    "Restore or unarchive the record before recovering its draft."
                )
            draft = script.draft
            if draft is None:
                raise RecordNotFoundError(f"Draft for script {identifier} was not found.")
            if draft.base_revision != script.current_revision:
                draft.recovery_status = "conflict"
                conflict = True
            else:
                metadata = json.loads(draft.metadata_snapshot)
                self._apply_draft_metadata(session, script, metadata)
                changed = script.source_text != draft.source_text
                script.source_text = draft.source_text
                changed = changed or json.loads(self._create_snapshot_metadata(script)) != metadata
                if changed:
                    script.current_revision += 1
                    script.modified_at = utc_now()
                    self._create_revision(
                        session,
                        script,
                        "Recovered autosaved draft",
                        reason=RevisionReason.MANUAL_SAVE,
                    )
                session.delete(draft)
                script.is_draft = False
                self._index_script(session, script)
                self._record_event(session, "draft-recovered", identifier)
            session.flush()
        if conflict:
            raise RevisionConflictError(
                "The draft is based on an older revision; compare it before recovering."
            )
        result = self.get_script(identifier)
        if result is None:
            raise RecordNotFoundError(f"Script record {identifier} was not found.")
        return result

    @staticmethod
    def _create_snapshot_metadata(script: ScriptRecord) -> str:
        return _json_text(_script_metadata(script))

    def _apply_draft_metadata(
        self, session: Session, script: ScriptRecord, metadata: dict[str, object]
    ) -> None:
        if not isinstance(metadata, dict):
            raise ValueError("Draft metadata must be a JSON object.")
        allowed = {
            "name",
            "description",
            "category_id",
            "category_name",
            "platform",
            "language",
            "risk_level",
            "review_status",
            "is_favorite",
            "author",
            "notes",
            "supported_boards",
            "required_libraries",
            "expected_behavior",
            "tag_ids",
            "tags",
        }
        unknown = set(metadata) - allowed
        if unknown:
            raise ValueError(f"Unsupported draft fields: {', '.join(sorted(unknown))}")
        name = metadata.get("name", script.name)
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Draft name is required.")
        category_id = metadata.get("category_id", script.category_id)
        if not isinstance(category_id, str):
            raise ValueError("Draft category is invalid.")
        self._category(session, category_id)
        risk = _risk_value(metadata.get("risk_level", script.risk_level))
        self._validate_risk(risk)
        status = _review_value(str(metadata.get("review_status", script.review_status)))
        if status == ReviewStatus.ARCHIVED.value:
            raise ValueError("A draft cannot archive a record.")
        for field in ("description", "platform", "language", "notes", "expected_behavior"):
            value = metadata.get(field, getattr(script, field))
            if not isinstance(value, str):
                raise ValueError(f"Draft {field} must be text.")
            setattr(script, field, value)
        for field, label in (
            ("supported_boards", "Supported boards"),
            ("required_libraries", "Required libraries"),
        ):
            value = metadata.get(field)
            if value is not None:
                if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
                    raise ValueError(f"Draft {label.lower()} are invalid.")
                setattr(script, field, _json_text(_validated_string_list(value, label)))
        author = metadata.get("author", script.author)
        if author is not None and not isinstance(author, str):
            raise ValueError("Draft author must be text or null.")
        script.name = name.strip()
        script.category_id = category_id
        script.risk_level = risk
        script.review_status = status
        favorite = metadata.get("is_favorite", script.is_favorite)
        if not isinstance(favorite, bool):
            raise ValueError("Draft favorite state must be boolean.")
        script.is_favorite = favorite
        script.author = author.strip() if author else None
        tag_ids = metadata.get("tag_ids")
        if tag_ids is not None:
            if not isinstance(tag_ids, list) or not all(isinstance(item, str) for item in tag_ids):
                raise ValueError("Draft tag identifiers are invalid.")
            tags = list(session.scalars(select(TagRecord).where(TagRecord.id.in_(tag_ids))))
            if len(tags) != len(set(tag_ids)):
                raise ValueError("One or more draft tags no longer exist.")
            script.tags = tags

    def discard_draft(self, identifier: str) -> None:
        with self._database.session_scope() as session:
            script = session.get(ScriptRecord, identifier)
            if script is None or script.draft is None:
                return
            session.delete(script.draft)
            script.is_draft = False
            self._record_event(session, "draft-discarded", identifier)

    def create_research_record(
        self,
        *,
        title: str,
        description: str = "",
        observed_behavior: str = "",
        risk_level: int | RiskLevel = RiskLevel.PURE_MALICE,
        reference_urls: Sequence[str] = (),
        attack_ids: Sequence[str] = (),
        defensive_observations: str = "",
        detection_considerations: str = "",
        mitigation_notes: str = "",
        review_status: ReviewStatus | str = ReviewStatus.RESTRICTED,
        research_restrictions: str = DEFAULT_RESEARCH_RESTRICTIONS,
    ) -> ResearchRecord:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Research title is required.")
        urls = list(dict.fromkeys(self._validate_reference_url(url) for url in reference_urls))
        identifiers = list(dict.fromkeys(self._validate_attack_id(item) for item in attack_ids))
        normalized_risk = _risk_value(risk_level)
        if normalized_risk is None:
            raise ValueError("Research records require a risk classification.")
        _validate_text_size(description, "Research documentation", MAX_DOCUMENT_BYTES)
        record = ResearchRecord(
            id=str(uuid4()),
            title=clean_title,
            description=description.strip(),
            observed_behavior=observed_behavior.strip(),
            risk_level=normalized_risk,
            reference_urls=_json_text(urls),
            attack_ids=_json_text(identifiers),
            defensive_observations=defensive_observations.strip(),
            detection_considerations=detection_considerations.strip(),
            mitigation_notes=mitigation_notes.strip(),
            review_status=_review_value(review_status),
            research_restrictions=research_restrictions.strip() or DEFAULT_RESEARCH_RESTRICTIONS,
        )
        with self._database.session_scope() as session:
            session.add(record)
            session.flush()
            _create_research_revision(
                session,
                record,
                "Initial research documentation",
                reason=RevisionReason.INITIAL,
            )
            self._index_research(session, record)
            self._record_event(session, "research-record-created", record.id)
            session.flush()
            return record

    @staticmethod
    def _validate_reference_url(value: str) -> str:
        parsed = urlsplit(value.strip())
        if parsed.scheme not in {"https", "http"} or not parsed.netloc:
            raise ValueError("References must be complete HTTP or HTTPS URLs.")
        return value.strip()

    @staticmethod
    def _validate_attack_id(value: str) -> str:
        clean = value.strip().upper()
        if not _ATTACK_ID.fullmatch(clean):
            raise ValueError(f"Invalid MITRE ATT&CK technique identifier: {value}")
        return clean

    def get_research_record(self, identifier: str) -> ResearchRecord | None:
        with self._database.session_scope() as session:
            return session.get(ResearchRecord, identifier)

    def list_research_records(
        self, *, query: str = "", review_status: ReviewStatus | str | None = None
    ) -> list[ResearchRecord]:
        if query.strip() and not _query_terms(query):
            return []
        status = _review_value(review_status) if review_status is not None else None
        with self._database.session_scope() as session:
            statement = select(ResearchRecord).order_by(ResearchRecord.modified_at.desc())
            if status is not None:
                statement = statement.where(ResearchRecord.review_status == status)
            records = list(session.scalars(statement))
            if not query.strip():
                return records
            ids = self._fts_ids(session, "research_search", query)
            if ids is not None:
                return [record for record in records if record.id in ids]
            terms = [term.casefold() for term in _query_terms(query)]
            return [
                record
                for record in records
                if all(
                    term
                    in " ".join(
                        (
                            record.title,
                            record.description,
                            record.observed_behavior,
                            record.attack_ids,
                            record.reference_urls,
                            record.defensive_observations,
                            record.detection_considerations,
                            record.mitigation_notes,
                            record.research_restrictions,
                        )
                    ).casefold()
                    for term in terms
                )
            ]

    def update_research_record(
        self, identifier: str, **changes: str | int | Sequence[str]
    ) -> ResearchRecord:
        allowed = {
            "title",
            "description",
            "observed_behavior",
            "risk_level",
            "reference_urls",
            "attack_ids",
            "defensive_observations",
            "detection_considerations",
            "mitigation_notes",
            "review_status",
            "research_restrictions",
        }
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"Unsupported research fields: {', '.join(sorted(unknown))}")
        with self._database.session_scope() as session:
            record = session.get(ResearchRecord, identifier)
            if record is None:
                raise RecordNotFoundError(f"Research record {identifier} was not found.")
            old_metadata = _json_text(_research_metadata(record))
            for key, value in changes.items():
                if key == "reference_urls":
                    value = _json_text(
                        list(dict.fromkeys(self._validate_reference_url(url) for url in value))
                    )
                elif key == "attack_ids":
                    value = _json_text(
                        list(dict.fromkeys(self._validate_attack_id(item) for item in value))
                    )
                elif key == "risk_level":
                    normalized = _risk_value(value)
                    if normalized is None:
                        raise ValueError("Research records require a risk classification.")
                    value = normalized
                elif key == "review_status":
                    value = _review_value(str(value))
                elif key == "title":
                    value = str(value).strip()
                    if not value:
                        raise ValueError("Research title is required.")
                elif isinstance(value, str):
                    _validate_text_size(value, "Research documentation", MAX_DOCUMENT_BYTES)
                    value = value.strip()
                setattr(record, key, value)
            new_metadata = _json_text(_research_metadata(record))
            if old_metadata != new_metadata:
                record.current_revision += 1
                record.modified_at = utc_now()
                _create_research_revision(
                    session,
                    record,
                    "Updated research documentation",
                    reason=RevisionReason.METADATA_UPDATE,
                )
                self._index_research(session, record)
                self._record_event(
                    session,
                    "research-record-modified",
                    identifier,
                    fields=sorted(changes),
                )
            session.flush()
            return record

    def delete_research_record(self, identifier: str) -> None:
        with self._database.session_scope() as session:
            record = session.get(ResearchRecord, identifier)
            if record is None:
                return
            if self._fts_exists(session, "research_search"):
                session.execute(
                    text("DELETE FROM research_search WHERE record_id=:record_id"),
                    {"record_id": identifier},
                )
            self._record_event(session, "research-record-deleted", identifier)
            # Remove descendants first so SQLite never attempts to null immutable links.
            revisions = session.scalars(
                select(ResearchRevisionRecord)
                .where(ResearchRevisionRecord.research_record_id == identifier)
                .order_by(ResearchRevisionRecord.revision_number.desc())
            )
            for revision in revisions:
                session.delete(revision)
                session.flush()
            session.delete(record)

"""Paginated, read-only audit event queries and sanitized diagnostic export."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

from sqlalchemy import Select, func, select

from scarab.database.manager import DatabaseManager
from scarab.models.entities import AuditEvent


@dataclass(frozen=True, slots=True)
class AuditFilters:
    query: str = ""
    start: date | datetime | None = None
    end: date | datetime | None = None
    category: str | None = None
    record_id: str | None = None
    revision_id: str | None = None
    severity: str | None = None
    result: str | None = None


class AuditService:
    def __init__(self, database: DatabaseManager) -> None:
        self._database = database

    def list_events(
        self,
        filters: AuditFilters = AuditFilters(),
        *,
        offset: int = 0,
        limit: int = 100,
        descending: bool = True,
    ) -> list[AuditEvent]:
        if offset < 0:
            raise ValueError("Audit offset cannot be negative.")
        if not 1 <= limit <= 500:
            raise ValueError("Audit page size must be between 1 and 500.")
        statement = self._filtered_statement(filters)
        order = AuditEvent.id.desc() if descending else AuditEvent.id.asc()
        with self._database.session_scope() as session:
            return list(session.scalars(statement.order_by(order).offset(offset).limit(limit)))

    def count_events(self, filters: AuditFilters = AuditFilters()) -> int:
        statement = select(func.count()).select_from(self._filtered_statement(filters).subquery())
        with self._database.session_scope() as session:
            return session.scalar(statement) or 0

    def get_event(self, event_id: int) -> AuditEvent | None:
        with self._database.session_scope() as session:
            return session.get(AuditEvent, event_id)

    @staticmethod
    def sanitized_json(events: list[AuditEvent]) -> str:
        payload = [
            {
                "event_id": event.id,
                "timestamp": event.created_at.isoformat(),
                "category": event.event_category or "Legacy",
                "action": event.action or event.event_type,
                "severity": event.severity or "unknown",
                "result": event.result or "unknown",
            }
            for event in events
        ]
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def _filtered_statement(self, filters: AuditFilters) -> Select[tuple[AuditEvent]]:
        statement = select(AuditEvent)
        if filters.query.strip():
            query = filters.query.strip()
            statement = statement.where(
                AuditEvent.event_type.contains(query, autoescape=True)
                | AuditEvent.action.contains(query, autoescape=True)
                | AuditEvent.event_category.contains(query, autoescape=True)
                | AuditEvent.record_id.contains(query, autoescape=True)
                | AuditEvent.revision_id.contains(query, autoescape=True)
                | AuditEvent.details.contains(query, autoescape=True)
            )
        if filters.category:
            statement = statement.where(AuditEvent.event_category == filters.category)
        if filters.record_id:
            statement = statement.where(AuditEvent.record_id == filters.record_id)
        if filters.revision_id:
            statement = statement.where(AuditEvent.revision_id == filters.revision_id)
        if filters.severity:
            statement = statement.where(AuditEvent.severity == filters.severity)
        if filters.result:
            statement = statement.where(AuditEvent.result == filters.result)
        if filters.start is not None:
            start = _as_datetime(filters.start, end=False)
            statement = statement.where(AuditEvent.created_at >= start)
        if filters.end is not None:
            end = _as_datetime(filters.end, end=True)
            statement = statement.where(AuditEvent.created_at <= end)
        return statement


def _as_datetime(value: date | datetime, *, end: bool) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return datetime.combine(value, time.max if end else time.min, tzinfo=UTC)

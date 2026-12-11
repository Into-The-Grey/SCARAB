"""SQLite engine, migrations, seeding, and transaction boundaries."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import URL
from sqlalchemy.orm import Session, sessionmaker

from scarab.config import default_database_path
from scarab.models.classifications import CATEGORIES, RISK_CLASSIFICATIONS
from scarab.models.entities import AppSetting, AuditEvent, CategoryRecord, RiskRecord


class DatabaseManager:
    def __init__(self, path: Path | None = None) -> None:
        self.path = (path or default_database_path()).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = self._create_engine(self.path)
        self._session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)

    @staticmethod
    def _create_engine(path: Path) -> Engine:
        engine = create_engine(
            URL.create("sqlite", database=str(path)),
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection: sqlite3.Connection, _: object) -> None:
            connection.execute("PRAGMA foreign_keys=ON")

        return engine

    def _alembic_config(self) -> Config:
        package_root = Path(__file__).resolve().parents[1]
        if (package_root / "alembic.ini").is_file() and (package_root / "migrations").is_dir():
            root = package_root
        else:
            root = Path(__file__).resolve().parents[3]
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "migrations"))
        url = URL.create("sqlite", database=str(self.path)).render_as_string(hide_password=False)
        config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
        return config

    def migrate(self) -> None:
        try:
            command.upgrade(self._alembic_config(), "head")
        except Exception:
            self.engine.dispose()
            raise

    def initialize(self) -> None:
        self.migrate()
        with self.session_scope() as session:
            for category in CATEGORIES:
                session.merge(
                    CategoryRecord(
                        identifier=category.identifier.value,
                        name=category.name,
                        description=category.description,
                        restricted=category.restricted,
                    )
                )
            for risk in RISK_CLASSIFICATIONS:
                session.merge(
                    RiskRecord(
                        level=int(risk.level),
                        identifier=risk.identifier,
                        label=risk.label,
                        description=risk.description,
                        color_token=risk.color_token,
                        icon=risk.icon,
                        review_requirement=risk.review_requirement,
                        research_restriction=risk.research_restriction,
                    )
                )
        from scarab.hardware.profiles import BoardProfileService

        BoardProfileService(self).seed_bundled_profiles()

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        session = self._session_factory()
        try:
            with session.begin():
                yield session
        finally:
            session.close()

    def health_check(self) -> bool:
        with self.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            return True

    def schema_version(self) -> str:
        with self.engine.connect() as connection:
            row = connection.execute(
                text("SELECT version_num FROM alembic_version LIMIT 1")
            ).first()
        return str(row[0]) if row else "unversioned"

    def close(self) -> None:
        self.engine.dispose()

    def record_event(
        self,
        event_type: str,
        details: str,
        *,
        record_id: str | None = None,
        revision_id: str | None = None,
        event_category: str | None = None,
        severity: str = "info",
        result: str = "success",
    ) -> None:
        if record_id is None:
            try:
                parsed_details = json.loads(details)
            except json.JSONDecodeError:
                parsed_details = {}
            if isinstance(parsed_details, dict):
                candidate = parsed_details.get("record_id")
                record_id = candidate if isinstance(candidate, str) else None
                revision_candidate = parsed_details.get("revision_id")
                revision_id = (
                    revision_candidate if isinstance(revision_candidate, str) else revision_id
                )
        if event_category is None:
            event_category = (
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
                else "Integrity"
                if "integrity" in event_type
                else "Settings"
                if "setting" in event_type
                else "Application"
                if event_type == "application-started"
                else "Repository"
            )
        with self.session_scope() as session:
            session.add(
                AuditEvent(
                    event_type=event_type,
                    event_category=event_category,
                    action=event_type,
                    record_id=record_id,
                    revision_id=revision_id,
                    severity=severity,
                    result=result,
                    details=details,
                )
            )

    def read_setting(self, key: str, default: str | None = None) -> str | None:
        with self.session_scope() as session:
            record = session.get(AppSetting, key)
            return record.value if record is not None else default

    def write_setting(self, key: str, value: str) -> None:
        with self.session_scope() as session:
            current = session.get(AppSetting, key)
            if current is None:
                session.add(AppSetting(key=key, value=value))
            else:
                current.value = value

import json

from sqlalchemy import text

from scarab.models.classifications import CategoryId
from scarab.services.audit import AuditFilters, AuditService
from scarab.services.catalog import CatalogService
from scarab.services.chronicle import ChronicleService
from scarab.services.integrity import IntegrityService, IntegrityStatus


def test_integrity_verifies_new_script_and_documentation_history(database):
    catalog = CatalogService(database)
    script = catalog.create_script(
        name="Integrity sample",
        category_id=CategoryId.TEMPLATES.value,
        source_text="void setup() {}\n",
    )
    research = catalog.create_research_record(title="Documentation sample")

    report = IntegrityService(database).verify()

    assert report.status is IntegrityStatus.VERIFIED
    assert report.counts["scripts"] == 1
    assert report.counts["research_records"] == 1
    assert report.counts["script_revisions"] == 1
    assert report.counts["research_revisions"] == 1
    assert not any(item.status is IntegrityStatus.FAILURE for item in report.findings)
    assert script.id not in IntegrityService.sanitized_json(report)
    assert research.id not in IntegrityService.sanitized_json(report)


def test_integrity_reports_bad_checksum_without_rewriting_history(database):
    catalog = CatalogService(database)
    script = catalog.create_script(
        name="Checksum sample",
        category_id=CategoryId.TEMPLATES.value,
        source_text="preserve this source\n",
    )
    revision = catalog.list_revisions(script.id)[0]
    with database.engine.begin() as connection:
        connection.execute(text("DROP TRIGGER script_revisions_immutable"))
        connection.execute(
            text("UPDATE script_revisions SET content_checksum = 'invalid' WHERE id = :id"),
            {"id": revision.id},
        )

    report = IntegrityService(database).verify()

    assert report.status is IntegrityStatus.FAILURE
    assert any(item.code == "script-content-checksum" for item in report.findings)
    with database.engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT source_snapshot FROM script_revisions WHERE id = :id"),
                {"id": revision.id},
            ).scalar_one()
            == "preserve this source\n"
        )
        assert (
            connection.execute(
                text("SELECT content_checksum FROM script_revisions WHERE id = :id"),
                {"id": revision.id},
            ).scalar_one()
            == "invalid"
        )


def test_cancelled_integrity_check_is_pending(database):
    from threading import Event

    cancel_event = Event()
    cancel_event.set()

    report = IntegrityService(database).verify(cancel_event)

    assert report.cancelled
    assert report.status is IntegrityStatus.PENDING
    assert any(item.code == "verification-cancelled" for item in report.findings)
    assert AuditService(database).count_events(AuditFilters(query="integrity-check-cancelled")) == 1


def test_integrity_detects_same_count_index_drift_without_repair(database):
    catalog = CatalogService(database)
    script = catalog.create_script(name="Sample")
    catalog.create_script(name="Second")
    research = catalog.create_research_record(title="Documentation", description="Original")
    catalog.update_research_record(research.id, description="Replacement")
    ChronicleService(database).restore_research_revision(research.id, 1)
    assert [entry.id for entry in catalog.list_research_records(query="Original")] == [research.id]
    assert IntegrityService(database).verify().status is IntegrityStatus.VERIFIED
    with database.engine.begin() as connection:
        connection.execute(
            text("UPDATE script_search SET record_id = 'orphan' WHERE record_id = :id"),
            {"id": script.id},
        )
        connection.execute(text("UPDATE research_search SET description = 'Stale'"))

    findings = {
        finding.code: finding.message for finding in IntegrityService(database).verify().findings
    }
    assert "1 missing, 1 orphaned" in findings["script-search-index-consistency"]
    assert "1 stale" in findings["research-search-index-consistency"]
    with database.engine.connect() as connection:
        assert (
            connection.execute(text("SELECT description FROM research_search")).scalar_one()
            == "Stale"
        )


def test_audit_filters_combine_and_sanitized_export_excludes_private_details(database):
    catalog = CatalogService(database)
    script = catalog.create_script(
        name="Private title should not be exported",
        category_id=CategoryId.TEMPLATES.value,
        source_text="private source must never enter audit data",
    )
    service = AuditService(database)
    filters = AuditFilters(
        query="revision-created",
        category="Revision",
        record_id=script.id,
        severity="info",
        result="success",
    )

    events = service.list_events(filters, limit=10)
    exported = service.sanitized_json(events)

    assert service.count_events(filters) == len(events) == 1
    assert events[0].revision_id is not None
    assert "private source" not in exported
    assert script.id not in exported
    assert "revision-created" in exported
    assert json.loads(exported)[0]["category"] == "Revision"

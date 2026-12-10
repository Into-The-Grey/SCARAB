import hashlib
import json

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from scarab.models.chronicle import RevisionReason
from scarab.models.classifications import CategoryId, RiskLevel
from scarab.services.catalog import CatalogService
from scarab.services.chronicle import ChronicleService, HistoryRecordType


@pytest.fixture
def catalog(database):
    return CatalogService(database)


def test_revisions_have_provenance_checksum_and_previous_reference(catalog, database):
    script = catalog.create_script(
        name="Chronicle test",
        category_id=CategoryId.TEMPLATES.value,
        source_text="first\n",
    )
    updated = catalog.update_script(
        script.id,
        name=script.name,
        description=script.description,
        category_id=script.category_id,
        platform=script.platform,
        language=script.language,
        source_text="second\n",
        risk_level=script.risk_level,
        review_status=script.review_status,
        notes=script.notes,
        author=script.author,
        change_summary="Changed source",
    )
    revisions = catalog.list_revisions(script.id)

    assert updated.current_revision == 2
    assert revisions[0].creation_reason == RevisionReason.INITIAL.value
    assert revisions[1].creation_reason == RevisionReason.MANUAL_SAVE.value
    assert revisions[1].previous_revision_id == revisions[0].id
    assert (
        revisions[1].metadata_checksum
        == hashlib.sha256(revisions[1].metadata_snapshot.encode()).hexdigest()
    )

    with pytest.raises(IntegrityError, match="immutable"), database.engine.begin() as connection:
        connection.execute(
            text("UPDATE script_revisions SET source_snapshot = 'changed' WHERE id = :id"),
            {"id": revisions[0].id},
        )


def test_checkpoints_bookmarks_titles_annotations_and_timeline(catalog, database):
    script = catalog.create_script(name="Timeline", category_id=CategoryId.TEMPLATES.value)
    chronicle = ChronicleService(database)
    revision = chronicle.list_revisions(HistoryRecordType.SCRIPT, script.id)[0]
    chronicle.set_revision_title(HistoryRecordType.SCRIPT, script.id, revision.id, "Baseline")
    checkpoint = chronicle.create_checkpoint(
        HistoryRecordType.SCRIPT,
        script.id,
        revision.revision_number,
        "Stable",
        description="Known good baseline",
    )
    assert chronicle.revision_title(HistoryRecordType.SCRIPT, revision.id) == "Baseline"
    assert chronicle.list_checkpoints(HistoryRecordType.SCRIPT, script.id)[0].id == checkpoint.id
    with pytest.raises(ValueError, match="already exists"):
        chronicle.create_checkpoint(HistoryRecordType.SCRIPT, script.id, 1, "stable")

    bookmark = chronicle.add_bookmark(
        HistoryRecordType.SCRIPT, script.id, revision.id, note="Review later"
    )
    assert revision.id in chronicle.bookmarked_revision_ids(HistoryRecordType.SCRIPT, script.id)
    assert (
        chronicle.add_bookmark(
            HistoryRecordType.SCRIPT, script.id, revision.id, note="Updated note"
        ).id
        == bookmark.id
    )
    assert chronicle.bookmark_note(HistoryRecordType.SCRIPT, revision.id) == "Updated note"
    annotation = chronicle.create_annotation(
        HistoryRecordType.SCRIPT,
        script.id,
        revision.id,
        title="Review",
        body="Metadata checked.",
        author_label="Local reviewer",
    )
    assert chronicle.list_annotations(HistoryRecordType.SCRIPT, revision.id, query="checked")
    chronicle.update_annotation(annotation.id, title="Reviewed", body="Updated note.")
    assert chronicle.timeline(HistoryRecordType.SCRIPT, script.id)
    chronicle.delete_annotation(annotation.id)
    chronicle.remove_bookmark(HistoryRecordType.SCRIPT, revision.id)
    chronicle.delete_checkpoint(checkpoint.id)
    assert chronicle.list_revisions(HistoryRecordType.SCRIPT, script.id)[0].id == revision.id


def test_research_history_and_restore_preserve_restrictions(catalog, database):
    research = catalog.create_research_record(
        title="Observation",
        description="First note",
        risk_level=RiskLevel.PURE_MALICE,
        review_status="restricted",
    )
    chronicle = ChronicleService(database)
    first_revision = chronicle.list_revisions(HistoryRecordType.RESEARCH, research.id)[0]
    catalog.update_research_record(
        research.id,
        title="Observation",
        description="Updated note",
        risk_level=int(RiskLevel.CRITICAL),
        review_status="pending-review",
    )
    current = catalog.get_research_record(research.id)
    assert current is not None
    assert current.current_revision == 2

    restored = chronicle.restore_research_revision(research.id, 1)

    assert restored.description == "First note"
    assert restored.risk_level == int(RiskLevel.CRITICAL)
    assert restored.review_status == "pending-review"
    revisions = chronicle.list_revisions(HistoryRecordType.RESEARCH, research.id)
    assert revisions[0].creation_reason == RevisionReason.RESTORATION.value
    assert revisions[0].restoration_source_id == first_revision.id
    assert "source_text" not in json.loads(revisions[-1].metadata_snapshot)


def test_script_metadata_restore_is_opt_in_and_preserves_current_restrictions(
    catalog,
):
    script = catalog.create_script(
        name="Restore metadata",
        category_id=CategoryId.TEMPLATES.value,
        description="Original metadata",
        source_text="original\n",
        risk_level=RiskLevel.BENIGN,
        review_status="reviewed",
    )
    catalog.update_script(
        script.id,
        name=script.name,
        description="Current metadata",
        category_id=script.category_id,
        platform=script.platform,
        language=script.language,
        source_text="current\n",
        risk_level=RiskLevel.LOW_RISK,
        review_status="pending-review",
        notes=script.notes,
        author=script.author,
    )

    content_only = catalog.restore_revision(script.id, 1)
    assert content_only.source_text == "original\n"
    assert content_only.description == "Current metadata"

    restored = catalog.restore_revision(script.id, 1, restore_metadata=True)
    assert restored.description == "Original metadata"
    assert restored.risk_level == RiskLevel.LOW_RISK
    assert restored.review_status == "pending-review"


def test_retention_preview_keeps_references_without_changing_history(catalog, database):
    record = catalog.create_research_record(title="Retention fixture", description="Snapshot one")
    chronicle = ChronicleService(database)
    for number in range(2, 5):
        catalog.update_research_record(record.id, description=f"Snapshot {number}")
    revisions = chronicle.list_revisions("research", record.id)
    chronicle.create_checkpoint("research", record.id, 1, "Baseline")
    chronicle.add_bookmark("research", record.id, revisions[-2].id)
    with database.engine.connect() as connection:
        changes = connection.execute(text("SELECT total_changes()")).scalar_one()
        preview = chronicle.preview_retention("research", record.id, 1)
        assert connection.execute(text("SELECT total_changes()")).scalar_one() == changes
    assert preview.kept == (4, 2, 1)
    assert preview.candidates == (3,)
    assert [item.id for item in chronicle.list_revisions("research", record.id)] == [
        item.id for item in revisions
    ]
    assert preview.snapshot_bytes > preview.candidate_bytes > 0
    assert chronicle.preview_retention("research", record.id, 0).candidates == ()
    with pytest.raises(ValueError, match="positive count"):
        chronicle.preview_retention("research", record.id, -1)


def test_explicit_research_deletion_preserves_other_history(catalog, database):
    record = catalog.create_research_record(title="Delete fixture", description="First")
    other = catalog.create_research_record(title="Independent history")
    chronicle = ChronicleService(database)
    catalog.update_research_record(record.id, description="Second")
    chronicle.restore_research_revision(record.id, 1)
    latest, _, initial = chronicle.list_revisions("research", record.id)
    assert latest.restoration_source_id == initial.id
    chronicle.create_checkpoint("research", record.id, 1, "Original")
    chronicle.add_bookmark("research", record.id, latest.id)
    other_revision = chronicle.list_revisions("research", other.id)[0]
    catalog.delete_research_record(record.id)
    assert catalog.get_research_record(record.id) is None
    assert not chronicle.list_revisions("research", record.id)
    assert not chronicle.list_checkpoints("research", record.id)
    assert not chronicle.bookmarked_revision_ids("research", record.id)
    assert chronicle.list_revisions("research", other.id)[0].id == other_revision.id
    with pytest.raises(IntegrityError, match="immutable"), database.engine.begin() as connection:
        connection.execute(
            text("UPDATE research_revisions SET metadata_snapshot = '{}' WHERE id = :id"),
            {"id": other_revision.id},
        )

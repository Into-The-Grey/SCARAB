import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from scarab.models.catalog import ScriptRecord
from scarab.models.classifications import CategoryId, RiskLevel
from scarab.services.catalog import (
    CatalogService,
    DuplicateTagError,
    ReviewStatus,
    RevisionConflictError,
    ScriptPolicyError,
)


@pytest.fixture
def catalog(database):
    return CatalogService(database)


def test_script_revisions_are_created_only_for_changed_content(catalog):
    script = catalog.create_script(
        name="Serial Monitor",
        description="Print a benign diagnostic line.",
        category_id=CategoryId.DIAGNOSTICS.value,
        platform="Arduino Uno",
        language="Arduino C++",
        source_text="void setup() { Serial.begin(9600); }",
    )
    assert script.current_revision == 1
    assert script.review_status == ReviewStatus.UNREVIEWED.value
    assert script.risk_level is None

    updated = catalog.update_script(
        script.id,
        name="Serial Monitor",
        description="Print an updated diagnostic line.",
        category_id=CategoryId.DIAGNOSTICS.value,
        platform="Arduino Uno",
        language="Arduino C++",
        source_text="void setup() { Serial.begin(115200); }",
        risk_level=script.risk_level,
        review_status=script.review_status,
        notes="Reviewed on a bench board.",
        author="Local user",
    )
    assert updated.current_revision == 2
    assert [revision.revision_number for revision in catalog.list_revisions(script.id)] == [1, 2]
    assert all(
        len(revision.content_checksum) == 64 for revision in catalog.list_revisions(script.id)
    )

    unchanged = catalog.update_script(
        script.id,
        name=updated.name,
        description=updated.description,
        category_id=updated.category_id,
        platform=updated.platform,
        language=updated.language,
        source_text=updated.source_text,
        risk_level=updated.risk_level,
        review_status=updated.review_status,
        notes=updated.notes,
        author=updated.author,
    )
    assert unchanged.current_revision == 2


def test_tags_are_normalized_searchable_and_unique(catalog):
    script = catalog.create_script(
        name="Sensor Reader",
        description="Read a sensor value.",
        category_id=CategoryId.DIAGNOSTICS.value,
        platform="Arduino Uno",
        language="Arduino C++",
        source_text="void setup() {}",
    )
    tag = catalog.create_tag("Bench Safety")
    catalog.assign_tags(script.id, [tag.id])

    assert catalog.list_scripts(query="bench safety")[0].id == script.id
    assert catalog.list_scripts(tag_id=tag.id)[0].id == script.id
    with pytest.raises(DuplicateTagError):
        catalog.create_tag("  BENCH   SAFETY ")


def test_search_supports_phrases_and_combined_filters(catalog):
    matching = catalog.create_script(
        name="Serial Monitor",
        description="Show a sensor reading.",
        category_id=CategoryId.DIAGNOSTICS.value,
        platform="Arduino Uno",
        language="Arduino C++",
        source_text='Serial.println("temperature");',
    )
    catalog.create_script(
        name="Network Status",
        description="Show a connection status.",
        category_id=CategoryId.PRODUCTIVITY.value,
        platform="ESP32",
        language="Arduino C++",
        source_text='Serial.println("status");',
    )
    catalog.favorite_script(matching.id, True)

    results = catalog.list_scripts(
        query='"sensor reading"',
        category_id=CategoryId.DIAGNOSTICS.value,
        platform="Arduino Uno",
        favorite=True,
    )
    assert [script.id for script in results] == [matching.id]


def test_archived_deleted_and_restored_records_have_distinct_states(catalog):
    script = catalog.create_script(
        name="Temporary",
        description="A record for lifecycle tests.",
        category_id=CategoryId.TEMPLATES.value,
        platform="Any",
        language="Arduino C++",
        source_text="void setup() {}",
    )
    catalog.archive_script(script.id)
    assert catalog.list_scripts() == []
    assert [item.id for item in catalog.list_scripts(archived=True)] == [script.id]

    catalog.unarchive_script(script.id)
    catalog.soft_delete_script(script.id)
    assert catalog.list_scripts() == []
    assert [item.id for item in catalog.list_scripts(trash=True)] == [script.id]
    catalog.restore_script(script.id)
    assert [item.id for item in catalog.list_scripts()] == [script.id]

    catalog.soft_delete_script(script.id)
    catalog.permanently_delete_script(script.id)
    assert catalog.get_script(script.id) is None


def test_level_five_and_restricted_category_cannot_be_script_records(catalog):
    with pytest.raises(ScriptPolicyError):
        catalog.create_script(
            name="Restricted",
            description="Must remain documentation-only.",
            category_id=CategoryId.PURE_MALICE.value,
            platform="Any",
            language="Arduino C++",
            source_text="",
        )
    with pytest.raises(ScriptPolicyError):
        catalog.create_script(
            name="Critical",
            description="Level five cannot have executable source.",
            category_id=CategoryId.DIAGNOSTICS.value,
            platform="Arduino Uno",
            language="Arduino C++",
            source_text="",
            risk_level=RiskLevel.PURE_MALICE,
        )


def test_research_records_are_separate_and_search_metadata_only(catalog):
    record = catalog.create_research_record(
        title="USB device observation",
        description="Document an observed device response.",
        observed_behavior="The test board enumerated normally.",
        reference_urls=["https://example.invalid/reference"],
        attack_ids=["T0000"],
        defensive_observations="No unexpected behavior was observed.",
        detection_considerations="Review device enumeration logs.",
        mitigation_notes="Use an approved lab device.",
        review_status=ReviewStatus.RESTRICTED,
    )

    assert catalog.get_research_record(record.id).title == record.title
    assert catalog.list_research_records(query="enumeration logs")[0].id == record.id
    assert catalog.get_script(record.id) is None
    assert not hasattr(record, "source_text")


def test_search_uses_safe_fallback_without_fts5(catalog, database):
    script = catalog.create_script(
        name="Fallback Search",
        description="A local record for the fallback path.",
        category_id=CategoryId.DIAGNOSTICS.value,
        platform="Arduino Uno",
        language="Arduino C++",
        source_text="void setup() {}",
    )
    with database.engine.begin() as connection:
        connection.execute(text("DROP TABLE script_search"))
        connection.execute(text("DROP TABLE research_search"))

    assert catalog.list_scripts(query="fallback path")[0].id == script.id


def test_persistence_layer_rejects_restricted_script_rows(database):
    with pytest.raises(IntegrityError), database.session_scope() as session:
        session.add(
            ScriptRecord(
                name="Restricted",
                category_id=CategoryId.PURE_MALICE.value,
                platform="Any",
                language="Arduino C++",
                source_text="",
                risk_level=int(RiskLevel.PURE_MALICE),
                review_status=ReviewStatus.UNREVIEWED.value,
                is_favorite=False,
                current_revision=1,
                is_draft=False,
                is_archived=False,
                notes="",
            )
        )


def test_draft_recovery_detects_a_newer_committed_revision(catalog):
    script = catalog.create_script(
        name="Draftable",
        description="Exercise local draft recovery.",
        category_id=CategoryId.TEMPLATES.value,
        platform="Any",
        language="Arduino C++",
        source_text="void setup() {}",
    )
    catalog.save_draft(script.id, source_text="void setup() { // draft\n}", base_revision=1)
    catalog.update_script(
        script.id,
        name=script.name,
        description=script.description,
        category_id=script.category_id,
        platform=script.platform,
        language=script.language,
        source_text="void setup() { Serial.begin(9600); }",
        risk_level=script.risk_level,
        review_status=script.review_status,
        notes=script.notes,
        author=script.author,
    )

    with pytest.raises(RevisionConflictError):
        catalog.recover_draft(script.id)
    assert catalog.get_draft(script.id).recovery_status == "conflict"


def test_draft_recovery_creates_a_revision(catalog):
    script = catalog.create_script(
        name="Recoverable",
        description="Exercise local draft recovery.",
        category_id=CategoryId.TEMPLATES.value,
        platform="Any",
        language="Arduino C++",
        source_text="void setup() {}",
    )
    catalog.save_draft(
        script.id,
        source_text="void setup() { Serial.begin(9600); }",
        base_revision=script.current_revision,
    )

    recovered = catalog.recover_draft(script.id)

    assert recovered.source_text == "void setup() { Serial.begin(9600); }"
    assert recovered.current_revision == 2
    assert catalog.get_draft(script.id) is None

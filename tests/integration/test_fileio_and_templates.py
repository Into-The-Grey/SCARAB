import json

import pytest

from scarab.models.catalog import ReviewStatus
from scarab.models.classifications import CategoryId, RiskLevel
from scarab.services.catalog import CatalogService
from scarab.services.fileio import ScriptFileService, safe_filename
from scarab.services.templates import (
    create_research_from_template,
    create_script_from_template,
    research_templates,
    script_templates,
)


def test_import_is_utf8_only_unreviewed_and_duplicate_safe(database, tmp_path):
    catalog = CatalogService(database)
    files = ScriptFileService(catalog, database)
    source = tmp_path / "serial-check.ino"
    source.write_text("void setup() {}\n", encoding="utf-8")

    first_id = files.import_ino(source)
    second_id = files.import_ino(source)
    first = catalog.get_script(first_id)
    second = catalog.get_script(second_id)

    assert first is not None and second is not None
    assert first.name == "serial-check"
    assert second.name == "serial-check (2)"
    assert first.risk_level is None
    assert first.review_status == ReviewStatus.UNREVIEWED.value
    assert first.source_text == "void setup() {}\n"

    source.write_bytes(b"\xff")
    with pytest.raises(UnicodeDecodeError):
        files.import_ino(source)


def test_source_and_research_exports_are_separate_and_overwrite_safe(database, tmp_path):
    catalog = CatalogService(database)
    files = ScriptFileService(catalog, database)
    script = catalog.create_script(
        name="../safe name",
        category_id=CategoryId.TEMPLATES.value,
        source_text='Serial.println("safe");\n',
    )
    ino = tmp_path / "safe.ino"
    assert files.export_ino(script.id, ino) == ino
    assert ino.read_text(encoding="utf-8") == 'Serial.println("safe");\n'
    with pytest.raises(FileExistsError):
        files.export_ino(script.id, ino)

    research = catalog.create_research_record(
        title="Defensive note",
        risk_level=RiskLevel.PURE_MALICE,
        defensive_observations="Restrict execution and preserve evidence.",
        reference_urls=["https://example.org/advisory"],
        attack_ids=["T0001.001"],
    )
    json_path = files.export_research(research, tmp_path / "research.json", format_name="json")
    exported = json.loads(json_path.read_text(encoding="utf-8"))
    assert exported["defensive_observations"] == "Restrict execution and preserve evidence."
    assert "source_text" not in exported
    markdown_path = files.export_research(
        research, tmp_path / "research.md", format_name="markdown"
    )
    assert "## Defensive observations" in markdown_path.read_text(encoding="utf-8")
    with pytest.raises(FileExistsError):
        files.export_research(research, json_path, format_name="json")


def test_curated_templates_preserve_script_and_research_boundaries(database):
    catalog = CatalogService(database)
    assert len(script_templates()) == 6
    assert len(research_templates()) == 3

    empty = create_script_from_template(catalog, "empty-sketch", name="My sketch")
    assert empty.name == "My sketch"
    assert empty.risk_level is None
    assert empty.review_status == ReviewStatus.UNREVIEWED.value
    assert empty.category_id == CategoryId.TEMPLATES.value

    diagnostic = create_script_from_template(catalog, "usb-serial-diagnostic")
    assert diagnostic.risk_level == int(RiskLevel.BENIGN)
    assert diagnostic.review_status == ReviewStatus.REVIEWED.value
    assert "Expected behavior: Prints a status line" in diagnostic.description
    assert "Required libraries: None" in diagnostic.description
    assert "USB serial" in diagnostic.source_text
    library_template = next(
        template
        for template in script_templates()
        if template.identifier == "usb-serial-diagnostic"
    )
    persisted = catalog.get_script(diagnostic.id)
    assert persisted is not None
    expected = {
        "supported_boards": list(library_template.supported_boards),
        "required_libraries": list(library_template.required_libraries),
        "expected_behavior": library_template.expected_behavior,
    }
    snapshot = json.loads(catalog.list_revisions(diagnostic.id)[0].metadata_snapshot)
    assert {key: snapshot[key] for key in expected} == expected
    assert json.loads(persisted.supported_boards) == expected["supported_boards"]
    assert json.loads(persisted.required_libraries) == expected["required_libraries"]
    assert persisted.expected_behavior == expected["expected_behavior"]

    documentation = create_research_from_template(catalog, "defensive-observation")
    assert documentation.risk_level == int(RiskLevel.PURE_MALICE)
    assert documentation.review_status == ReviewStatus.RESTRICTED.value
    assert not hasattr(documentation, "source_text")


def test_filename_sanitization_rejects_paths_and_reserved_names():
    assert safe_filename("../bad:name.ino") == "_bad_name.ino"
    assert safe_filename("CON") == "scarab-record"

"""Safe, local UTF-8 import and export for source and research documentation."""

from __future__ import annotations

import json
import re
from pathlib import Path

from scarab.database.manager import DatabaseManager
from scarab.models.chronicle import RevisionReason
from scarab.models.classifications import CategoryId, RiskLevel
from scarab.models.research import ResearchRecord
from scarab.services.catalog import MAX_SOURCE_BYTES, CatalogService, ScriptPolicyError

INVALID_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
WINDOWS_RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?$", re.IGNORECASE)


def safe_filename(value: str, *, fallback: str = "scarab-record") -> str:
    clean = INVALID_FILENAME.sub("_", value).strip(" .")
    clean = re.sub(r"\s+", " ", clean)
    if not clean or clean in {".", ".."} or WINDOWS_RESERVED.fullmatch(clean):
        clean = fallback
    return clean[:120]


class ScriptFileService:
    def __init__(self, catalog: CatalogService, database: DatabaseManager) -> None:
        self.catalog = catalog
        self.database = database

    def import_ino(self, path: Path) -> str:
        if path.suffix.casefold() != ".ino":
            raise ValueError("Only Arduino .ino files can be imported.")
        if path.stat().st_size > MAX_SOURCE_BYTES:
            raise ValueError(f"Source file exceeds the {MAX_SOURCE_BYTES}-byte limit.")
        data = path.read_bytes()
        source = data.decode("utf-8", errors="strict")
        if "\x00" in source:
            raise ValueError("The selected source file contains invalid UTF-8 text.")
        base_name = path.stem.strip() or "Imported Arduino sketch"
        used_names = {
            record.name.casefold() for record in self.catalog.list_scripts(query=f'"{base_name}"')
        }
        name = base_name
        suffix = 2
        while name.casefold() in used_names:
            name = f"{base_name} ({suffix})"
            suffix += 1
        record = self.catalog.create_script(
            name=name,
            description="Imported local .ino file. Review before authorized use.",
            category_id=CategoryId.TEMPLATES.value,
            platform="Any",
            language="Arduino C++",
            source_text=source,
            risk_level=None,
            review_status="unreviewed",
            change_summary="Imported unreviewed .ino file",
            creation_reason=RevisionReason.IMPORT,
        )
        self.database.record_event("record-imported", json.dumps({"record_id": record.id}))
        return record.id

    def export_ino(self, identifier: str, path: Path, *, overwrite: bool = False) -> Path:
        record = self.catalog.get_script(identifier)
        if record is None:
            raise ValueError("The selected script record no longer exists.")
        if record.risk_level == int(RiskLevel.PURE_MALICE) or record.category.restricted:
            raise ScriptPolicyError("Restricted research cannot be exported as executable source.")
        if record.deleted_at is not None or record.is_archived:
            raise ScriptPolicyError("Restore or unarchive the record before exporting it.")
        destination = path
        if destination.suffix.casefold() != ".ino":
            destination = destination.with_suffix(".ino")
        if destination.exists() and not overwrite:
            raise FileExistsError(destination)
        destination.write_bytes(record.source_text.encode("utf-8", errors="strict"))
        self.database.record_event(
            "record-exported",
            json.dumps({"record_id": record.id, "format": "ino"}, separators=(",", ":")),
        )
        return destination

    def export_research(
        self,
        record: ResearchRecord,
        path: Path,
        *,
        format_name: str,
        overwrite: bool = False,
    ) -> Path:
        if format_name not in {"markdown", "json"}:
            raise ValueError("Research documentation can be exported as Markdown or JSON.")
        destination = path.with_suffix(".md" if format_name == "markdown" else ".json")
        if destination.exists() and not overwrite:
            raise FileExistsError(destination)
        data = {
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
        content = (
            json.dumps(data, ensure_ascii=False, indent=2)
            if format_name == "json"
            else self._research_markdown(data)
        )
        destination.write_text(content, encoding="utf-8", newline="\n")
        self.database.record_event(
            "research-record-exported",
            json.dumps(
                {"record_id": record.id, "format": format_name},
                separators=(",", ":"),
            ),
        )
        return destination

    @staticmethod
    def _research_markdown(data: dict[str, object]) -> str:
        sections = [
            f"# {data['title']}",
            "",
            "## Description",
            str(data["description"]),
            "",
            "## Observed behavior",
            str(data["observed_behavior"]),
            "",
            "## Defensive observations",
            str(data["defensive_observations"]),
            "",
            "## Detection considerations",
            str(data["detection_considerations"]),
            "",
            "## Mitigation notes",
            str(data["mitigation_notes"]),
            "",
            "## References",
            *[f"- {url}" for url in data["reference_urls"]],
            "",
            "## ATT&CK references",
            *[f"- {identifier}" for identifier in data["attack_ids"]],
            "",
            "## Handling",
            f"- Risk classification: {data['risk_level']}",
            f"- Review status: {data['review_status']}",
            f"- Restrictions: {data['research_restrictions']}",
            "",
        ]
        return "\n".join(sections)

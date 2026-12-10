"""Curated, inert templates for ordinary development and documentation."""

from __future__ import annotations

from dataclasses import dataclass

from scarab.models.catalog import ReviewStatus, ScriptRecord
from scarab.models.classifications import CategoryId, RiskLevel
from scarab.models.research import ResearchRecord
from scarab.services.catalog import CatalogService


@dataclass(frozen=True, slots=True)
class ScriptTemplate:
    identifier: str
    name: str
    description: str
    category_id: str
    platform: str
    source_text: str
    required_libraries: tuple[str, ...]
    risk_level: int | None
    expected_behavior: str
    review_status: ReviewStatus

    @property
    def supported_boards(self) -> tuple[str, ...]:
        return (self.platform,)


@dataclass(frozen=True, slots=True)
class ResearchTemplate:
    identifier: str
    title: str
    description: str
    risk_level: RiskLevel
    observed_behavior: str
    defensive_observations: str
    detection_considerations: str
    mitigation_notes: str


_SCRIPT_TEMPLATES = (
    ScriptTemplate(
        "empty-sketch",
        "Empty Arduino sketch",
        "A minimal setup-and-loop starting point.",
        CategoryId.TEMPLATES.value,
        "Any Arduino-compatible board",
        "void setup() {\n}\n\nvoid loop() {\n}\n",
        (),
        None,
        "Compiles only when a user chooses to build it; it has no hardware side effects.",
        ReviewStatus.UNREVIEWED,
    ),
    ScriptTemplate(
        "serial-output",
        "Serial output demonstration",
        "Prints a fixed, non-sensitive message over USB serial.",
        CategoryId.DIAGNOSTICS.value,
        "Any Arduino-compatible board with USB serial",
        'void setup() {\n  Serial.begin(9600);\n  Serial.println("SCARAB serial check");\n}\n\n'
        "void loop() {\n}\n",
        (),
        int(RiskLevel.BENIGN),
        "Writes a fixed diagnostic message to the serial monitor.",
        ReviewStatus.REVIEWED,
    ),
    ScriptTemplate(
        "led-blink",
        "LED blink demonstration",
        "Toggles the board's built-in LED at a slow, visible interval.",
        CategoryId.TEMPLATES.value,
        "Any Arduino-compatible board with LED_BUILTIN",
        "void setup() {\n  pinMode(LED_BUILTIN, OUTPUT);\n}\n\n"
        "void loop() {\n"
        "  digitalWrite(LED_BUILTIN, HIGH);\n  delay(1000);\n"
        "  digitalWrite(LED_BUILTIN, LOW);\n  delay(1000);\n}\n",
        (),
        int(RiskLevel.BENIGN),
        "Blinks the board's built-in LED once per second.",
        ReviewStatus.REVIEWED,
    ),
    ScriptTemplate(
        "button-input",
        "Button input demonstration",
        "Reads a momentary button with the internal pull-up and prints its state.",
        CategoryId.DIAGNOSTICS.value,
        "Any Arduino-compatible board",
        "constexpr int BUTTON_PIN = 2;\n\nvoid setup() {\n"
        "  pinMode(BUTTON_PIN, INPUT_PULLUP);\n  Serial.begin(9600);\n}\n\n"
        "void loop() {\n"
        '  Serial.println(digitalRead(BUTTON_PIN) == LOW ? "pressed" : "released");\n'
        "  delay(250);\n}\n",
        (),
        int(RiskLevel.BENIGN),
        "Reports the state of a user-wired momentary button.",
        ReviewStatus.REVIEWED,
    ),
    ScriptTemplate(
        "analog-sensor",
        "Analog sensor reading demonstration",
        "Reads a single analog input and prints the numeric reading.",
        CategoryId.DIAGNOSTICS.value,
        "Any Arduino-compatible board with an analog input",
        "constexpr int SENSOR_PIN = A0;\n\nvoid setup() {\n  Serial.begin(9600);\n}\n\n"
        "void loop() {\n  Serial.println(analogRead(SENSOR_PIN));\n  delay(500);\n}\n",
        (),
        int(RiskLevel.BENIGN),
        "Reads A0 and prints its analog-to-digital converter value.",
        ReviewStatus.REVIEWED,
    ),
    ScriptTemplate(
        "usb-serial-diagnostic",
        "Non-destructive USB connectivity diagnostic",
        "Confirms USB serial communication by printing a fixed status message.",
        CategoryId.DIAGNOSTICS.value,
        "Any Arduino-compatible board with USB serial",
        "void setup() {\n  Serial.begin(9600);\n"
        '  Serial.println("USB serial connection ready");\n}\n\n'
        "void loop() {\n  delay(1000);\n}\n",
        (),
        int(RiskLevel.BENIGN),
        "Prints a status line; it does not enumerate, control, or modify USB devices.",
        ReviewStatus.REVIEWED,
    ),
)

_RESEARCH_TEMPLATES = (
    ResearchTemplate(
        "general-documentation",
        "General documentation",
        "Capture context and observations without executable content.",
        RiskLevel.LOW_RISK,
        "Describe the observation and its scope.",
        "Record defensive context and authorization notes.",
        "Document relevant signals and false-positive considerations.",
        "Record containment, remediation, and follow-up actions.",
    ),
    ResearchTemplate(
        "authorized-lab-plan",
        "Authorized lab test plan",
        "Document an explicitly authorized, isolated, non-destructive lab exercise.",
        RiskLevel.USE_WITH_CAUTION,
        "Describe the behavior being evaluated at a high level.",
        "Identify the owner, written authorization, scope, and isolation controls.",
        "List expected telemetry and the collection method.",
        "Describe stop conditions, cleanup, and remediation.",
    ),
    ResearchTemplate(
        "defensive-observation",
        "Defensive research observation",
        "Record a defensive observation, detection idea, and mitigations.",
        RiskLevel.PURE_MALICE,
        "Describe observed behavior without reproducing operational instructions.",
        "Summarize the defensive significance and evidence source.",
        "Document relevant detection opportunities and limitations.",
        "Record recommended containment and remediation steps.",
    ),
)


def script_templates() -> tuple[ScriptTemplate, ...]:
    return _SCRIPT_TEMPLATES


def research_templates() -> tuple[ResearchTemplate, ...]:
    return _RESEARCH_TEMPLATES


def create_script_from_template(
    catalog: CatalogService, identifier: str, *, name: str | None = None
) -> ScriptRecord:
    template = next(
        (item for item in _SCRIPT_TEMPLATES if item.identifier == identifier),
        None,
    )
    if template is None:
        raise ValueError(f"Unknown script template: {identifier}")
    libraries = ", ".join(template.required_libraries) or "None"
    description = (
        f"{template.description}\n\n"
        f"Expected behavior: {template.expected_behavior}\n"
        f"Required libraries: {libraries}"
    )
    return catalog.create_script(
        name=name or template.name,
        description=description,
        category_id=template.category_id,
        platform=template.platform,
        source_text=template.source_text,
        supported_boards=template.supported_boards,
        required_libraries=template.required_libraries,
        expected_behavior=template.expected_behavior,
        risk_level=template.risk_level,
        review_status=template.review_status,
        change_summary=f"Created from built-in template: {template.name}",
    )


def create_research_from_template(
    catalog: CatalogService, identifier: str, *, title: str | None = None
) -> ResearchRecord:
    template = next(
        (item for item in _RESEARCH_TEMPLATES if item.identifier == identifier),
        None,
    )
    if template is None:
        raise ValueError(f"Unknown documentation template: {identifier}")
    return catalog.create_research_record(
        title=title or template.title,
        description=template.description,
        observed_behavior=template.observed_behavior,
        risk_level=template.risk_level,
        defensive_observations=template.defensive_observations,
        detection_considerations=template.detection_considerations,
        mitigation_notes=template.mitigation_notes,
        review_status=(
            ReviewStatus.RESTRICTED
            if template.risk_level is RiskLevel.PURE_MALICE
            else ReviewStatus.UNREVIEWED
        ),
    )

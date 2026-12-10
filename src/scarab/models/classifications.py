"""Canonical category and risk definitions."""

from dataclasses import dataclass
from enum import IntEnum, StrEnum


class CategoryId(StrEnum):
    WINDOWS = "windows"
    MACOS = "macos"
    LINUX = "linux"
    CROSS_PLATFORM = "cross-platform"
    DIAGNOSTICS = "diagnostics"
    HID_TESTING = "hid-testing"
    SECURITY_VALIDATION = "security-validation"
    PRODUCTIVITY = "productivity"
    TEMPLATES = "templates"
    EXPERIMENTAL = "experimental"
    RED_TEAM = "red-team"
    BLUE_TEAM = "blue-team"
    PURE_MALICE = "pure-malice"


@dataclass(frozen=True, slots=True)
class CategoryDefinition:
    identifier: CategoryId
    name: str
    description: str
    restricted: bool = False


CATEGORIES = (
    CategoryDefinition(CategoryId.WINDOWS, "Windows", "Windows platform resources."),
    CategoryDefinition(CategoryId.MACOS, "macOS", "macOS platform resources."),
    CategoryDefinition(CategoryId.LINUX, "Linux", "Linux platform resources."),
    CategoryDefinition(
        CategoryId.CROSS_PLATFORM, "Cross-platform", "Resources intended for multiple platforms."
    ),
    CategoryDefinition(
        CategoryId.DIAGNOSTICS, "Diagnostics", "Benign device and system diagnostics."
    ),
    CategoryDefinition(
        CategoryId.HID_TESTING, "HID Testing", "Authorized, non-destructive HID testing."
    ),
    CategoryDefinition(
        CategoryId.SECURITY_VALIDATION,
        "Security Validation",
        "Defensive and explicitly authorized security validation.",
    ),
    CategoryDefinition(CategoryId.PRODUCTIVITY, "Productivity", "Benign productivity automation."),
    CategoryDefinition(CategoryId.TEMPLATES, "Templates", "Non-operational starter templates."),
    CategoryDefinition(CategoryId.EXPERIMENTAL, "Experimental", "Unverified research metadata."),
    CategoryDefinition(
        CategoryId.RED_TEAM, "Red Team", "Authorized red-team engagement documentation."
    ),
    CategoryDefinition(
        CategoryId.BLUE_TEAM, "Blue Team", "Defensive and incident-response documentation."
    ),
    CategoryDefinition(
        CategoryId.PURE_MALICE,
        "Pure Malice — Restricted Research",
        "Quarantined defensive research metadata only; execution and deployment are prohibited.",
        restricted=True,
    ),
)


class RiskLevel(IntEnum):
    BENIGN = 0
    LOW_RISK = 1
    USE_WITH_CAUTION = 2
    USE_WITH_EXTREME_CAUTION = 3
    CRITICAL = 4
    PURE_MALICE = 5


@dataclass(frozen=True, slots=True)
class RiskDefinition:
    level: RiskLevel
    identifier: str
    label: str
    description: str
    color_token: str
    icon: str
    review_requirement: str
    research_restriction: str


RISK_CLASSIFICATIONS = (
    RiskDefinition(
        RiskLevel.BENIGN,
        "benign",
        "Benign",
        "Reviewed and assessed as non-harmful within its stated scope.",
        "support-success",
        "checkmark",
        "Periodic review.",
        "Normal local catalog handling.",
    ),
    RiskDefinition(
        RiskLevel.LOW_RISK,
        "low-risk",
        "Low Risk",
        "Limited risk; review scope and prerequisites before authorized use.",
        "support-information",
        "information",
        "Review before use.",
        "Keep documented scope and authorization.",
    ),
    RiskDefinition(
        RiskLevel.USE_WITH_CAUTION,
        "use-with-caution",
        "Use With Caution",
        "Requires a documented review and controlled environment.",
        "support-warning",
        "warning",
        "Peer review and explicit authorization.",
        "Do not use outside an approved test environment.",
    ),
    RiskDefinition(
        RiskLevel.USE_WITH_EXTREME_CAUTION,
        "use-with-extreme-caution",
        "Use With Extreme Caution",
        "Elevated risk; require formal approval and independent review.",
        "support-error",
        "warning",
        "Formal approval and independent review.",
        "Keep non-deployable until a future approved workflow exists.",
    ),
    RiskDefinition(
        RiskLevel.CRITICAL,
        "critical",
        "Critical",
        "Critical risk; retain only for tightly controlled defensive analysis.",
        "support-error",
        "warning",
        "Security-owner approval and documented justification.",
        "Quarantined metadata; no operational use.",
    ),
    RiskDefinition(
        RiskLevel.PURE_MALICE,
        "pure-malice",
        "Pure Malice",
        "Restricted threat research classification; not a benignity or safety label.",
        "support-error",
        "locked",
        "Restricted research approval and audit trail.",
        "Metadata and documentation only; non-executable and non-deployable.",
    ),
)

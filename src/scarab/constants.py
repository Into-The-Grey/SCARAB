"""Stable application-wide identifiers and navigation metadata."""

from dataclasses import dataclass

APP_DISPLAY_NAME = "SCARAB"
APP_DESCRIPTION = "Script Catalog and Arduino Repository for Automation Builds"
DEFAULT_THEME = "gray100"
NAVIGATION_PAGES = (
    ("overview", "Overview", "home"),
    ("script-library", "Script Library", "catalog"),
    ("categories", "Categories", "category"),
    ("favorites", "Favorites", "star"),
    ("hardware", "Hardware", "chip"),
    ("engagements", "Engagements", "document"),
    ("research-vault", "Research Vault", "locked"),
    ("audit-logs", "Audit Logs", "audit"),
    ("settings", "Settings", "settings"),
)


@dataclass(frozen=True, slots=True)
class NavigationItem:
    identifier: str
    title: str
    icon: str

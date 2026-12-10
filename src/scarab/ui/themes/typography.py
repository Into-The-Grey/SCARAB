"""Bundled IBM Plex registration and semantic font helpers."""

import logging
from pathlib import Path
from types import MappingProxyType

from PySide6.QtGui import QFont, QFontDatabase

FONT_DIR = Path(__file__).resolve().parents[2] / "resources" / "fonts"
FONT_FILES = {
    "IBMPlexSans": "plex-sans/IBMPlexSans-Regular.ttf",
    "IBMPlexSansMedium": "plex-sans/IBMPlexSans-Medium.ttf",
    "IBMPlexMono": "plex-mono/IBMPlexMono-Regular.ttf",
    "IBMPlexSansCondensedSemiBold": "plex-sans-condensed/IBMPlexSansCondensed-SemiBold.ttf",
}
TYPE_SIZES = MappingProxyType(
    {
        "wordmark": 24,
        "page-heading": 28,
        "section-heading": 20,
        "subsection-heading": 16,
        "body": 14,
        "label": 12,
    }
)


def register_fonts() -> dict[str, bool]:
    """Register available bundled fonts; Qt's platform font remains the fallback."""
    result: dict[str, bool] = {}
    for family, filename in FONT_FILES.items():
        path = FONT_DIR / filename
        if not path.is_file():
            logging.warning("Bundled font is missing; using the platform fallback: %s", path)
            result[family] = False
            continue
        loaded = QFontDatabase.addApplicationFont(str(path)) >= 0
        if not loaded:
            logging.warning(
                "Qt could not register bundled font; using the platform fallback: %s", path
            )
        result[family] = loaded
    return result


def interface_font(size: int = TYPE_SIZES["body"], medium: bool = False) -> QFont:
    font = QFont("IBM Plex Sans")
    font.setPointSize(size)
    if medium:
        font.setWeight(QFont.Weight.Medium)
    return font


def code_font(size: int = TYPE_SIZES["body"]) -> QFont:
    font = QFont("IBM Plex Mono")
    font.setPointSize(size)
    return font


def wordmark_font(size: int = TYPE_SIZES["wordmark"]) -> QFont:
    font = QFont("IBM Plex Sans Condensed")
    font.setPointSize(size)
    font.setWeight(QFont.Weight.DemiBold)
    return font

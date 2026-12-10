"""Carbon v10 semantic color-token mappings for Qt widgets."""

import re
from enum import StrEnum
from types import MappingProxyType


class ThemeName(StrEnum):
    WHITE = "white"
    GRAY10 = "gray10"
    GRAY90 = "gray90"
    GRAY100 = "gray100"
    SYSTEM = "system"


REQUIRED_TOKENS = frozenset(
    {
        "background",
        "background-hover",
        "background-active",
        "background-selected",
        "layer-01",
        "layer-02",
        "layer-03",
        "layer-hover",
        "layer-active",
        "layer-selected",
        "field",
        "border-subtle",
        "border-strong",
        "border-interactive",
        "text-primary",
        "text-secondary",
        "text-placeholder",
        "text-disabled",
        "text-inverse",
        "text-on-warning",
        "icon-primary",
        "icon-secondary",
        "icon-disabled",
        "link-primary",
        "link-hover",
        "focus",
        "interactive",
        "button-primary",
        "button-secondary",
        "button-tertiary",
        "button-danger",
        "support-success",
        "support-warning",
        "support-error",
        "support-information",
        "overlay",
    }
)
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_RGBA_COLOR = re.compile(
    r"^rgba\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*(?:0|1|0?\.\d+)\s*\)$"
)

_PALETTES: dict[ThemeName, dict[str, str]] = {
    ThemeName.WHITE: {
        "background": "#ffffff",
        "background-hover": "#e5e5e5",
        "background-active": "#c6c6c6",
        "background-selected": "#e0e0e0",
        "layer-01": "#f4f4f4",
        "layer-02": "#ffffff",
        "layer-03": "#e0e0e0",
        "layer-hover": "#e5e5e5",
        "layer-active": "#c6c6c6",
        "layer-selected": "#e0e0e0",
        "field": "#f4f4f4",
        "border-subtle": "#e0e0e0",
        "border-strong": "#8d8d8d",
        "text-primary": "#161616",
        "text-secondary": "#525252",
        "text-placeholder": "#525252",
        "text-disabled": "#c6c6c6",
        "text-inverse": "#ffffff",
        "text-on-warning": "#161616",
        "icon-primary": "#161616",
        "icon-secondary": "#525252",
        "icon-disabled": "#c6c6c6",
        "overlay": "rgba(22, 22, 22, 0.5)",
        "interactive": "#0f62fe",
        "focus": "#0f62fe",
        "border-interactive": "#0f62fe",
        "link-primary": "#0f62fe",
        "link-hover": "#0043ce",
        "button-primary": "#0f62fe",
        "button-secondary": "#393939",
        "button-tertiary": "#0f62fe",
        "button-danger": "#da1e28",
        "support-success": "#198038",
        "support-warning": "#f1c21b",
        "support-error": "#da1e28",
        "support-information": "#0043ce",
    },
    ThemeName.GRAY10: {
        "background": "#f4f4f4",
        "background-hover": "#e5e5e5",
        "background-active": "#c6c6c6",
        "background-selected": "#e0e0e0",
        "layer-01": "#ffffff",
        "layer-02": "#f4f4f4",
        "layer-03": "#e0e0e0",
        "layer-hover": "#e5e5e5",
        "layer-active": "#c6c6c6",
        "layer-selected": "#e0e0e0",
        "field": "#ffffff",
        "border-subtle": "#e0e0e0",
        "border-strong": "#8d8d8d",
        "text-primary": "#161616",
        "text-secondary": "#525252",
        "text-placeholder": "#525252",
        "text-disabled": "#c6c6c6",
        "text-inverse": "#ffffff",
        "text-on-warning": "#161616",
        "icon-primary": "#161616",
        "icon-secondary": "#525252",
        "icon-disabled": "#c6c6c6",
        "overlay": "rgba(22, 22, 22, 0.5)",
        "interactive": "#0f62fe",
        "focus": "#0f62fe",
        "border-interactive": "#0f62fe",
        "link-primary": "#0f62fe",
        "link-hover": "#0043ce",
        "button-primary": "#0f62fe",
        "button-secondary": "#393939",
        "button-tertiary": "#0f62fe",
        "button-danger": "#da1e28",
        "support-success": "#198038",
        "support-warning": "#f1c21b",
        "support-error": "#da1e28",
        "support-information": "#0043ce",
    },
    ThemeName.GRAY90: {
        "background": "#262626",
        "background-hover": "#4c4c4c",
        "background-active": "#6f6f6f",
        "background-selected": "#525252",
        "layer-01": "#393939",
        "layer-02": "#525252",
        "layer-03": "#525252",
        "layer-hover": "#4c4c4c",
        "layer-active": "#6f6f6f",
        "layer-selected": "#525252",
        "field": "#393939",
        "border-subtle": "#525252",
        "border-strong": "#8d8d8d",
        "text-primary": "#f4f4f4",
        "text-secondary": "#c6c6c6",
        "text-placeholder": "#c6c6c6",
        "text-disabled": "#6f6f6f",
        "text-inverse": "#161616",
        "text-on-warning": "#161616",
        "icon-primary": "#f4f4f4",
        "icon-secondary": "#c6c6c6",
        "icon-disabled": "#6f6f6f",
        "overlay": "rgba(0, 0, 0, 0.65)",
        "interactive": "#4589ff",
        "focus": "#ffffff",
        "border-interactive": "#4589ff",
        "link-primary": "#78a9ff",
        "link-hover": "#a6c8ff",
        "button-primary": "#0f62fe",
        "button-secondary": "#6f6f6f",
        "button-tertiary": "#ffffff",
        "button-danger": "#da1e28",
        "support-success": "#42be65",
        "support-warning": "#f1c21b",
        "support-error": "#ff6161",
        "support-information": "#4589ff",
    },
    ThemeName.GRAY100: {
        "background": "#161616",
        "background-hover": "#353535",
        "background-active": "#525252",
        "background-selected": "#393939",
        "layer-01": "#262626",
        "layer-02": "#393939",
        "layer-03": "#393939",
        "layer-hover": "#353535",
        "layer-active": "#525252",
        "layer-selected": "#393939",
        "field": "#262626",
        "border-subtle": "#393939",
        "border-strong": "#8d8d8d",
        "text-primary": "#f4f4f4",
        "text-secondary": "#c6c6c6",
        "text-placeholder": "#c6c6c6",
        "text-disabled": "#525252",
        "text-inverse": "#161616",
        "text-on-warning": "#161616",
        "icon-primary": "#f4f4f4",
        "icon-secondary": "#c6c6c6",
        "icon-disabled": "#525252",
        "overlay": "rgba(0, 0, 0, 0.65)",
        "interactive": "#4589ff",
        "focus": "#ffffff",
        "border-interactive": "#4589ff",
        "link-primary": "#78a9ff",
        "link-hover": "#a6c8ff",
        "button-primary": "#0f62fe",
        "button-secondary": "#6f6f6f",
        "button-tertiary": "#ffffff",
        "button-danger": "#da1e28",
        "support-success": "#42be65",
        "support-warning": "#f1c21b",
        "support-error": "#fa4d56",
        "support-information": "#4589ff",
    },
}


def theme_tokens(theme: ThemeName) -> MappingProxyType[str, str]:
    if theme is ThemeName.SYSTEM:
        raise ValueError("Resolve the System theme before requesting its color tokens.")
    palette = _PALETTES[theme]
    missing = REQUIRED_TOKENS.difference(palette)
    if missing:
        raise ValueError(f"Theme {theme.value} is missing tokens: {', '.join(sorted(missing))}")
    return MappingProxyType(palette)


def validate_theme_tokens(theme: ThemeName) -> None:
    tokens = theme_tokens(theme)
    invalid = [
        key
        for key, value in tokens.items()
        if not (_HEX_COLOR.fullmatch(value) or _RGBA_COLOR.fullmatch(value))
    ]
    if invalid:
        raise ValueError(f"Theme {theme.value} has invalid colors: {', '.join(invalid)}")

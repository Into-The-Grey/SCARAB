import pytest
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from scarab.ui.themes.spacing import SPACING
from scarab.ui.themes.theme_manager import ThemeManager
from scarab.ui.themes.tokens import (
    HARDWARE_STATUS_TOKENS,
    REQUIRED_TOKENS,
    ThemeName,
    theme_tokens,
    validate_theme_tokens,
)
from scarab.ui.themes.typography import register_fonts


def _contrast_ratio(foreground: str, background: str) -> float:
    def luminance(color: str) -> float:
        channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
        linear = [
            channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
            for channel in channels
        ]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    lighter, darker = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


@pytest.mark.parametrize(
    "theme",
    [ThemeName.WHITE, ThemeName.GRAY10, ThemeName.GRAY90, ThemeName.GRAY100],
)
def test_theme_tokens_validate_and_apply(theme, qapp):
    validate_theme_tokens(theme)
    assert theme_tokens(theme).keys() >= REQUIRED_TOKENS

    manager = ThemeManager()
    manager.apply(theme, qapp)
    assert (
        qapp.palette().color(QPalette.ColorRole.Window).name() == theme_tokens(theme)["background"]
    )


def test_gray_100_is_default_and_system_resolves(qapp):
    manager = ThemeManager()
    assert manager.selected_theme is ThemeName.GRAY100
    assert manager.resolve(ThemeName.SYSTEM) in (ThemeName.WHITE, ThemeName.GRAY100)


def test_core_palette_values_match_carbon_v10_reference():
    expected_backgrounds = {
        ThemeName.WHITE: "#ffffff",
        ThemeName.GRAY10: "#f4f4f4",
        ThemeName.GRAY90: "#262626",
        ThemeName.GRAY100: "#161616",
    }
    for theme, background in expected_backgrounds.items():
        assert theme_tokens(theme)["background"] == background
        assert theme_tokens(theme)["button-primary"] == "#0f62fe"


def test_carbon_spacing_scale_is_centralized():
    assert tuple(SPACING.values()) == (2, 4, 8, 12, 16, 24, 32, 40, 48, 64, 80, 96, 160)


@pytest.mark.parametrize(
    "theme",
    [ThemeName.WHITE, ThemeName.GRAY10, ThemeName.GRAY90, ThemeName.GRAY100],
)
def test_accessibility_critical_token_pairs_meet_wcag_minimum(theme, qapp):
    tokens = theme_tokens(theme)
    text_pairs = (
        ("text-primary", "background"),
        ("text-secondary", "background"),
        ("text-primary", "layer-01"),
        ("text-placeholder", "field"),
        ("text-inverse", "support-success"),
        ("text-inverse", "support-information"),
        ("text-inverse", "support-error"),
        ("text-on-warning", "support-warning"),
    )
    for foreground, background in text_pairs:
        assert _contrast_ratio(tokens[foreground], tokens[background]) >= 4.5, (
            theme,
            foreground,
            background,
        )

    for state, role in HARDWARE_STATUS_TOKENS.items():
        assert _contrast_ratio(tokens["text-primary"], tokens[role]) >= 4.5, (theme, state)
        assert f'QLabel[hardwareStatus="{state}"]' in ThemeManager.stylesheet(tokens)

    ui_pairs = (
        ("border-strong", "layer-01"),
        ("focus", "background-selected"),
        ("focus", "field"),
    )
    for foreground, background in ui_pairs:
        assert _contrast_ratio(tokens[foreground], tokens[background]) >= 3, (
            theme,
            foreground,
            background,
        )

    ThemeManager().apply(theme, qapp)
    assert (
        qapp.palette().color(QPalette.ColorRole.PlaceholderText).name()
        == tokens["text-placeholder"]
    )


def test_bundled_font_variants_register(qapp):
    assert all(register_fonts().values())


def test_qapplication_fixture_is_available(qapp):
    assert isinstance(QApplication.instance(), QApplication)

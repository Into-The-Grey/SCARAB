"""Runtime theme selection and application-wide Qt palette updates."""

from collections.abc import Mapping

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette

from scarab.ui.themes.spacing import spacing
from scarab.ui.themes.tokens import (
    HARDWARE_STATUS_TOKENS,
    ThemeName,
    theme_tokens,
    validate_theme_tokens,
)
from scarab.ui.themes.typography import TYPE_SIZES


class ThemeManager(QObject):
    theme_changed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._selected = ThemeName.GRAY100

    @property
    def selected_theme(self) -> ThemeName:
        return self._selected

    @staticmethod
    def themes() -> tuple[ThemeName, ...]:
        return tuple(ThemeName)

    @staticmethod
    def resolve(theme: ThemeName) -> ThemeName:
        if theme is not ThemeName.SYSTEM:
            return theme
        hints = QGuiApplication.styleHints()
        return ThemeName.GRAY100 if hints.colorScheme() == Qt.ColorScheme.Dark else ThemeName.WHITE

    def apply(self, theme: ThemeName, application: QGuiApplication) -> None:
        resolved = self.resolve(theme)
        validate_theme_tokens(resolved)
        tokens = theme_tokens(resolved)
        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Window, QColor(tokens["background"]))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(tokens["text-primary"]))
        palette.setColor(QPalette.ColorRole.Base, QColor(tokens["field"]))
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(tokens["text-placeholder"]))
        palette.setColor(QPalette.ColorRole.AlternateBase, QColor(tokens["layer-01"]))
        palette.setColor(QPalette.ColorRole.Text, QColor(tokens["text-primary"]))
        palette.setColor(QPalette.ColorRole.Button, QColor(tokens["layer-01"]))
        palette.setColor(QPalette.ColorRole.ButtonText, QColor(tokens["text-primary"]))
        palette.setColor(QPalette.ColorRole.Highlight, QColor(tokens["interactive"]))
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor(tokens["text-inverse"]))
        palette.setColor(
            QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(tokens["text-disabled"])
        )
        self._selected = theme
        application.setPalette(palette)
        application.setStyleSheet(self.stylesheet(tokens))
        self.theme_changed.emit(theme.value)

    @staticmethod
    def stylesheet(tokens: Mapping[str, str]) -> str:
        hardware_status = "\n".join(
            f'QLabel[hardwareStatus="{state}"] {{ background-color: {tokens[role]}; }}'
            for state, role in HARDWARE_STATUS_TOKENS.items()
        )
        return f"""
            QWidget {{
                color: {tokens["text-primary"]};
                background-color: {tokens["background"]};
                font-family: "IBM Plex Sans", "Helvetica Neue", sans-serif;
            }}
            QLabel#wordmark {{
                font-family: "IBM Plex Sans Condensed", "IBM Plex Sans", sans-serif;
                font-size: {TYPE_SIZES["wordmark"]}px;
                font-weight: 600;
            }}
            QLabel#pageHeading {{
                font-size: {TYPE_SIZES["page-heading"]}px;
                font-weight: 400;
            }}
            QLabel#sectionHeading {{
                font-size: {TYPE_SIZES["section-heading"]}px;
                font-weight: 500;
            }}
            QLabel#secondaryText {{
                color: {tokens["text-secondary"]};
            }}
            QLabel#factValue {{
                font-size: {TYPE_SIZES["section-heading"]}px;
                font-weight: 500;
            }}
            QLabel#emptyStateHeading {{
                font-size: {TYPE_SIZES["subsection-heading"]}px;
                font-weight: 600;
            }}
            QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {{
                background-color: {tokens["field"]};
                border: 1px solid {tokens["border-strong"]};
                border-bottom: 2px solid {tokens["border-strong"]};
                padding: {spacing("spacing-03")}px {spacing("spacing-03")}px;
                selection-background-color: {tokens["interactive"]};
            }}
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus,
            QPlainTextEdit:focus, QTextEdit:focus {{
                border: 2px solid {tokens["focus"]};
            }}
            QPushButton {{
                background-color: {tokens["layer-01"]};
                border: 1px solid {tokens["border-strong"]};
                padding: {spacing("spacing-03")}px {spacing("spacing-05")}px;
                text-align: left;
            }}
            QPushButton:hover, QToolButton:hover {{
                background-color: {tokens["background-hover"]};
            }}
            QPushButton:checked, QToolButton:checked {{
                background-color: {tokens["background-selected"]};
                border-left: 3px solid {tokens["focus"]};
            }}
            QPushButton:focus, QToolButton:focus {{
                border: 2px solid {tokens["focus"]};
            }}
            QPushButton:disabled {{
                color: {tokens["text-disabled"]};
            }}
            QHeaderView::section {{
                background-color: {tokens["layer-01"]};
                color: {tokens["text-primary"]};
                border: 0;
                border-bottom: 1px solid {tokens["border-strong"]};
                padding: {spacing("spacing-03")}px;
                font-weight: 600;
            }}
            QTableWidget, QTableView, QTreeWidget, QListWidget {{
                background-color: {tokens["background"]};
                alternate-background-color: {tokens["layer-01"]};
                gridline-color: {tokens["border-strong"]};
                border: 1px solid {tokens["border-strong"]};
            }}
            QStatusBar, QMenuBar, QMenu {{
                background-color: {tokens["layer-01"]};
            }}
            QFrame[role="panel"] {{
                background-color: {tokens["layer-01"]};
                border-right: 1px solid {tokens["border-subtle"]};
            }}
            {hardware_status}
        """

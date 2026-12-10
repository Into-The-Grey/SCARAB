"""Reusable Carbon-inspired Qt building blocks."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from scarab.models.classifications import RiskDefinition
from scarab.ui.themes.icon_manager import IconManager
from scarab.ui.themes.spacing import spacing
from scarab.ui.themes.tokens import ThemeName, theme_tokens


class EmptyState(QFrame):
    def __init__(self, title: str, message: str, icon: str = "document") -> None:
        super().__init__()
        self.icon_name = icon
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            spacing("spacing-06"),
            spacing("spacing-06"),
            spacing("spacing-06"),
            spacing("spacing-06"),
        )
        layout.setSpacing(spacing("spacing-03"))
        self.icon_label = QLabel()
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_color = theme_tokens(ThemeName.GRAY100)["icon-primary"]
        self.icon_label.setPixmap(IconManager.icon(icon, color=icon_color, size=32).pixmap(32, 32))
        self.heading = QLabel(title)
        self.heading.setObjectName("emptyStateHeading")
        self.heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.heading.setTextFormat(Qt.TextFormat.PlainText)
        self.message = QLabel(message)
        self.message.setObjectName("emptyStateMessage")
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.icon_label)
        layout.addWidget(self.heading)
        layout.addWidget(self.message)
        self.setFrameShape(QFrame.Shape.NoFrame)

    def set_icon_color(self, color: str) -> None:
        self.icon_label.setPixmap(
            IconManager.icon(self.icon_name, color=color, size=32).pixmap(32, 32)
        )


class RiskTag(QLabel):
    def __init__(self, definition: RiskDefinition, theme: ThemeName = ThemeName.GRAY100) -> None:
        super().__init__(definition.label)
        tokens = theme_tokens(theme)
        self.setAccessibleName(f"Risk classification: {definition.label}")
        self.setToolTip(
            f"{definition.description}\nReview: {definition.review_requirement}\n"
            f"Restriction: {definition.research_restriction}"
        )
        text_token = (
            "text-on-warning" if definition.color_token == "support-warning" else "text-inverse"
        )
        self.setStyleSheet(
            f"QLabel {{ background: {tokens[definition.color_token]}; "
            f"color: {tokens[text_token]}; "
            f"padding: {spacing('spacing-01')}px {spacing('spacing-03')}px; }}"
        )


class IconButton(QPushButton):
    def __init__(self, label: str, icon_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAccessibleName(label)
        self.setToolTip(label)
        self.setText("")
        self.setIcon(IconManager.icon(icon_name))
        target_size = spacing("spacing-08")
        self.setFixedSize(target_size, target_size)


class SectionHeading(QWidget):
    def __init__(self, title: str, description: str = "") -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(spacing("spacing-02"))
        heading = QLabel(title)
        heading.setObjectName("sectionHeading")
        layout.addWidget(heading)
        if description:
            detail = QLabel(description)
            detail.setObjectName("secondaryText")
            detail.setWordWrap(True)
            layout.addWidget(detail)


class InlineStatus(QWidget):
    def __init__(
        self,
        label: str,
        value: str,
        icon: str = "checkmark",
        theme: ThemeName = ThemeName.GRAY100,
    ) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        marker = QLabel()
        icon_color = theme_tokens(theme)["icon-primary"]
        marker.setPixmap(IconManager.icon(icon, color=icon_color, size=16).pixmap(16, 16))
        value_label = QLabel(value)
        value_label.setObjectName("secondaryText")
        layout.addWidget(marker)
        layout.addWidget(QLabel(label))
        layout.addStretch(1)
        layout.addWidget(value_label)

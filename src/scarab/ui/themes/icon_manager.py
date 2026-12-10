"""Centralized loading and recoloring for bundled Carbon SVG icons."""

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ICON_DIR = Path(__file__).resolve().parents[2] / "resources" / "icons" / "carbon"
ICON_ALIASES = {
    "home": "dashboard",
    "catalog": "data",
    "category": "folder",
    "star": "favorite",
    "chip": "data",
    "audit": "document",
    "information": "document",
}


class IconManager:
    @staticmethod
    def icon(
        name: str,
        color: str | None = None,
        size: int = 20,
        *,
        hover_color: str | None = None,
        disabled_color: str | None = None,
        selected_color: str | None = None,
    ) -> QIcon:
        path = ICON_DIR / f"{ICON_ALIASES.get(name, name)}.svg"
        if not path.is_file():
            raise FileNotFoundError(f"Carbon icon resource not found: {path}")
        if color is None:
            return QIcon(str(path))
        icon = QIcon()
        icon.addPixmap(IconManager._render(path, color, size), QIcon.Mode.Normal)
        icon.addPixmap(
            IconManager._render(path, hover_color or color, size),
            QIcon.Mode.Active,
        )
        icon.addPixmap(
            IconManager._render(path, disabled_color or color, size),
            QIcon.Mode.Disabled,
        )
        icon.addPixmap(
            IconManager._render(path, selected_color or color, size),
            QIcon.Mode.Selected,
        )
        return icon

    @staticmethod
    def _render(path: Path, color: str, size: int) -> QPixmap:
        markup = path.read_text(encoding="utf-8").replace("<svg ", f'<svg fill="{color}" ', 1)
        renderer = QSvgRenderer(markup.encode("utf-8"))
        screen = QGuiApplication.primaryScreen()
        ratio = screen.devicePixelRatio() if screen is not None else 1.0
        pixmap = QPixmap(QSize(round(size * ratio), round(size * ratio)))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        return pixmap

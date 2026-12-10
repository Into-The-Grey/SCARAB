"""SCARAB process entry point."""

import logging
import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from scarab import __version__
from scarab.config import APP_AUTHOR, APP_NAME
from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.ui.main_window import MainWindow
from scarab.ui.themes.theme_manager import ThemeManager
from scarab.ui.themes.tokens import ThemeName
from scarab.ui.themes.typography import TYPE_SIZES, interface_font, register_fonts


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    application = QApplication(sys.argv)
    application.setApplicationName(APP_NAME)
    application.setOrganizationName(APP_AUTHOR)
    application.setApplicationVersion(__version__)
    register_fonts()

    database = DatabaseManager()
    try:
        database.initialize()
        database.record_event("application-started", f"SCARAB {__version__}")
    except Exception as error:
        logging.exception("Could not initialize the SCARAB database.")
        QMessageBox.critical(
            None,
            "SCARAB could not start",
            f"The local database could not be initialized.\n\n{error}",
        )
        database.close()
        return 1

    settings = SettingsRepository(database)
    theme_manager = ThemeManager()

    def apply_theme(theme: ThemeName) -> None:
        settings.set("appearance.theme", theme.value)
        theme_manager.apply(theme, application)

    try:
        saved_theme = ThemeName(str(settings.get("appearance.theme", ThemeName.GRAY100.value)))
    except ValueError:
        logging.warning("Invalid stored theme; using Gray 100.")
        saved_theme = ThemeName.GRAY100
    theme_manager.apply(saved_theme, application)
    application.setFont(
        interface_font(round(TYPE_SIZES["body"] * int(settings.get("appearance.scale", 100)) / 100))
    )
    window = MainWindow(database, settings, theme_manager, apply_theme)
    window.show()
    try:
        return application.exec()
    finally:
        database.close()


if __name__ == "__main__":
    raise SystemExit(main())

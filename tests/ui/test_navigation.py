import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from scarab.database.repositories import SettingsRepository
from scarab.ui.components import EmptyState
from scarab.ui.main_window import MainWindow
from scarab.ui.themes.theme_manager import ThemeManager
from scarab.ui.themes.tokens import ThemeName
from scarab.ui.views import ScriptLibraryPage, SettingsPage


def test_navigation_and_empty_states_are_real_views(qtbot, database, tmp_path):
    application = QApplication.instance()
    assert application is not None
    theme_manager = ThemeManager()
    theme_manager.apply(ThemeName.GRAY100, application)
    window = MainWindow(
        database,
        SettingsRepository(database),
        theme_manager,
        lambda theme: theme_manager.apply(theme, application),
        QSettings(str(tmp_path / "window.ini"), QSettings.Format.IniFormat),
    )
    qtbot.addWidget(window)
    window.show()
    assert "Database: Connected" in window.statusBar().currentMessage()
    assert "Hardware: Not connected" in window.statusBar().currentMessage()

    for page_id in (
        "overview",
        "script-library",
        "categories",
        "favorites",
        "hardware",
        "engagements",
        "research-vault",
        "audit-logs",
        "settings",
    ):
        window.navigate(page_id)
        assert window.stack.currentWidget() is window._pages[page_id]
        assert window._nav_buttons[page_id].isChecked()

    research_page = window._pages["research-vault"]
    empty_state = research_page.findChild(EmptyState)
    assert empty_state is not None
    assert "non-executable" in empty_state.message.text()
    with pytest.raises(ValueError, match="Unknown navigation page"):
        window.navigate("unknown")

    library = window._pages["script-library"]
    assert isinstance(library, ScriptLibraryPage)
    window.navigate("script-library")
    library.search.setText("<b>missing</b>")
    qtbot.waitUntil(lambda: library.empty_state.heading.text() == "No matching records")
    assert library.empty_state.heading.text() == "No matching records"
    assert library.empty_state.message.text() == (
        'No script records match "<b>missing</b>". Clear search or adjust filters.'
    )
    assert library.empty_state.message.textFormat().name == "PlainText"
    assert library.clear_search.isVisible()
    library.clear_search.click()
    assert library.search.text() == ""
    assert library.empty_state.heading.text() == "No script records"
    assert not library.clear_search.isVisible()


def test_settings_theme_navigation_persists_without_restart(qtbot, database, tmp_path):
    application = QApplication.instance()
    assert application is not None
    theme_manager = ThemeManager()
    theme_manager.apply(ThemeName.GRAY100, application)
    repository = SettingsRepository(database)

    def apply_theme(theme):
        repository.set("appearance.theme", theme.value)
        theme_manager.apply(theme, application)

    window = MainWindow(
        database,
        repository,
        theme_manager,
        apply_theme,
        QSettings(str(tmp_path / "window.ini"), QSettings.Format.IniFormat),
    )
    qtbot.addWidget(window)
    window.navigate("categories")
    assert SettingsRepository(database).get("navigation.current_page") == "categories"
    settings_page = window._pages["settings"]
    assert isinstance(settings_page, SettingsPage)
    settings_page.theme.setCurrentIndex(settings_page.theme.findData(ThemeName.WHITE.value))
    assert theme_manager.selected_theme is ThemeName.WHITE
    assert repository.get("appearance.theme") == ThemeName.WHITE.value
    settings_page.code_size.setValue(16)
    assert settings_page.code_preview.font().pointSize() == 16
    assert repository.get("appearance.code_font_size") == 16

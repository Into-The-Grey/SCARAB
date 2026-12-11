from dataclasses import replace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from scarab.database.repositories import SettingsRepository
from scarab.hardware.discovery import HardwareDiscoveryService
from scarab.hardware.simulation import SimulatedDiscoveryBackend, SimulatedScan
from scarab.ui import main_window
from scarab.ui.components import EmptyState
from scarab.ui.hardware_runtime import HardwareScanResult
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


def test_native_notification_capability_opt_in_and_throttling(
    qtbot, database, tmp_path, monkeypatch
):
    class Tray:
        supported = False
        isSystemTrayAvailable = staticmethod(lambda: True)
        supportsMessages = staticmethod(lambda: Tray.supported)
        MessageIcon = main_window.QSystemTrayIcon.MessageIcon

        def __init__(self, _icon, _parent):
            self.messages = []
            self.visible = False

        def setToolTip(self, _text):
            pass

        def show(self):
            self.visible = True

        def hide(self):
            self.visible = False

        def deleteLater(self):
            pass

        def showMessage(self, title, text, *_args):
            self.messages.append((title, text))

    discovery = HardwareDiscoveryService(SimulatedDiscoveryBackend([SimulatedScan(())]))
    monkeypatch.setattr(main_window, "default_discovery_service", lambda: discovery)
    monkeypatch.setattr(main_window, "QSystemTrayIcon", Tray)
    monkeypatch.setattr(main_window, "monotonic", lambda: 100.0)
    settings = SettingsRepository(database)
    settings.set("hardware.desktop_notifications", "false")
    window = MainWindow(
        database,
        settings,
        ThemeManager(),
        lambda _theme: None,
        QSettings(str(tmp_path / "tray.ini"), QSettings.Format.IniFormat),
    )
    qtbot.addWidget(window)
    assert window._tray_icon is None

    window._configure_hardware_notifications(True)
    assert "unavailable" in window.statusBar().currentMessage()
    Tray.supported = True
    window._configure_hardware_notifications(True)
    tray = window._tray_icon
    assert tray is not None and tray.visible
    simulated = discovery.discover()
    window._hardware_scan_completed(HardwareScanResult(simulated, ("private-id",)))
    assert tray.messages == []
    physical = replace(simulated, simulated=False)
    for _ in range(2):
        window._hardware_scan_completed(HardwareScanResult(physical, ("private-id",)))
    assert tray.messages == [("Hardware inventory changed", "1 device record(s) changed.")]
    window._configure_hardware_notifications(False)
    assert window._tray_icon is None and not tray.visible

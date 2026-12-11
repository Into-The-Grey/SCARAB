"""Carbon-inspired QMainWindow application shell."""

from collections.abc import Callable
from pathlib import Path
from time import monotonic

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction, QCloseEvent, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from scarab import __version__
from scarab.constants import APP_DISPLAY_NAME, NAVIGATION_PAGES
from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.hardware.platforms import default_discovery_service
from scarab.services.catalog import CatalogService
from scarab.services.fileio import ScriptFileService
from scarab.ui.components import EmptyState, SectionHeading
from scarab.ui.hardware_runtime import HardwareMonitor, HardwareScanResult
from scarab.ui.hardware_workspace import HardwarePage
from scarab.ui.research import ResearchVaultPage
from scarab.ui.themes.icon_manager import IconManager
from scarab.ui.themes.spacing import spacing
from scarab.ui.themes.theme_manager import ThemeManager
from scarab.ui.themes.tokens import ThemeName, theme_tokens
from scarab.ui.themes.typography import TYPE_SIZES, interface_font, wordmark_font
from scarab.ui.views import (
    AuditPage,
    CategoriesPage,
    OverviewPage,
    PlaceholderPage,
    ScriptLibraryPage,
    SettingsPage,
)


class MainWindow(QMainWindow):
    def __init__(
        self,
        database: DatabaseManager,
        settings: SettingsRepository,
        theme_manager: ThemeManager,
        on_theme_change: Callable[[ThemeName], None],
        window_settings: QSettings | None = None,
    ) -> None:
        super().__init__()
        self.database = database
        self.settings = settings
        self.theme_manager = theme_manager
        self._on_theme_change = on_theme_change
        self._window_settings = window_settings or QSettings("SCARAB", "SCARAB")
        self._nav_buttons: dict[str, QPushButton] = {}
        self._pages: dict[str, QWidget] = {}
        self.hardware_monitor = HardwareMonitor(
            database,
            default_discovery_service(),
            persist_connection_history=settings.get("hardware.persist_connection_history", True)
            is True,
        )
        self._tray_icon: QSystemTrayIcon | None = None
        self._last_hardware_notification = float("-inf")
        self.setWindowTitle(f"{APP_DISPLAY_NAME} — Script Catalog and Arduino Repository")
        app_icon = (
            Path(__file__).resolve().parents[1] / "resources" / "icons" / "scarab" / "scarab.svg"
        )
        self.setWindowIcon(QIcon(str(app_icon)))
        self.setMinimumSize(1000, 650)
        self.resize(1440, 900)
        self.setAccessibleName(APP_DISPLAY_NAME)
        self._build_shell()
        self._build_menu()
        self.hardware_monitor.scan_completed.connect(self._hardware_scan_completed)
        self.hardware_monitor.scan_failed.connect(
            lambda message: self.statusBar().showMessage(f"Hardware discovery failed: {message}")
        )
        self.hardware_monitor.scan_cancelled.connect(
            lambda: self.statusBar().showMessage("Hardware discovery cancelled.")
        )
        self._set_density(str(settings.get("appearance.table_density", "comfortable")))
        self.theme_manager.theme_changed.connect(self._on_theme_changed)
        self._update_icon_colors(self.theme_manager.selected_theme.value)
        self._apply_hardware_theme(self.theme_manager.selected_theme)
        self._restore_geometry()
        saved_page = str(settings.get("navigation.current_page", "overview"))
        self.navigate(saved_page if saved_page in self._pages else "overview")
        self._configure_hardware_monitor(initial=True)

    def _build_shell(self) -> None:
        container = QWidget()
        root = QVBoxLayout(container)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())
        self.workspace = QSplitter(Qt.Orientation.Horizontal)
        self.workspace.setChildrenCollapsible(False)
        self.workspace.addWidget(self._build_navigation())
        self.stack = QStackedWidget()
        for identifier, title, _icon in NAVIGATION_PAGES:
            page = self._create_page(identifier, title)
            self._pages[identifier] = page
            self.stack.addWidget(page)
        self.workspace.addWidget(self.stack)
        self.workspace.setStretchFactor(0, 0)
        self.workspace.setStretchFactor(1, 1)
        self.workspace.setSizes([220, 1220])
        root.addWidget(self.workspace, 1)
        self.setCentralWidget(container)
        self._restore_sidebar_state()
        self.setStatusBar(self._build_status_bar())

    def _build_header(self) -> QWidget:
        header = QWidget()
        header.setObjectName("globalHeader")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(
            spacing("spacing-05"),
            spacing("spacing-03"),
            spacing("spacing-05"),
            spacing("spacing-03"),
        )
        wordmark = QLabel("SCARAB")
        wordmark.setObjectName("wordmark")
        wordmark.setFont(wordmark_font())
        layout.addWidget(wordmark)
        self.workspace_context = QLabel("Overview")
        self.workspace_context.setObjectName("secondaryText")
        layout.addWidget(self.workspace_context)
        layout.addStretch(1)
        search_label = QLabel("Search")
        self.global_search = QLineEdit()
        search_label.setBuddy(self.global_search)
        layout.addWidget(search_label)
        self.global_search.setPlaceholderText("Search the library")
        self.global_search.setAccessibleName("Application search")
        self.global_search.setMaximumWidth(360)
        self.global_search.returnPressed.connect(self._search_library)
        layout.addWidget(self.global_search)
        settings_button = QPushButton("Settings")
        settings_button.setIcon(IconManager.icon("settings"))
        settings_button.clicked.connect(lambda: self.navigate("settings"))
        settings_button.setAccessibleName("Open Settings")
        settings_button.setObjectName("openSettings")
        layout.addWidget(settings_button)
        return header

    def _build_navigation(self) -> QWidget:
        navigation = QWidget()
        navigation.setObjectName("sideNavigation")
        navigation.setProperty("role", "panel")
        layout = QVBoxLayout(navigation)
        layout.setContentsMargins(
            spacing("spacing-03"),
            spacing("spacing-04"),
            spacing("spacing-03"),
            spacing("spacing-03"),
        )
        layout.addWidget(SectionHeading("Workspace"))
        for identifier, title, icon_name in NAVIGATION_PAGES:
            button = QPushButton(title)
            button.setIcon(IconManager.icon(icon_name))
            button.setCheckable(True)
            button.setAccessibleName(title)
            button.setMinimumHeight(40)
            button.clicked.connect(lambda _checked=False, key=identifier: self.navigate(key))
            self._nav_buttons[identifier] = button
            layout.addWidget(button)
        layout.addStretch(1)
        return navigation

    def _create_page(self, identifier: str, title: str) -> QWidget:
        if identifier == "overview":
            return OverviewPage(self.database)
        if identifier == "script-library":
            page = ScriptLibraryPage(
                self.settings,
                CatalogService(self.database),
                self.database,
                lambda: self.theme_manager.resolve(self.theme_manager.selected_theme),
            )
            page.research_record_created.connect(self._open_research_record)
            return page
        if identifier == "research-vault":
            catalog = CatalogService(self.database)
            return ResearchVaultPage(
                catalog,
                ScriptFileService(catalog, self.database),
                database=self.database,
                settings=self.settings,
                theme_provider=lambda: self.theme_manager.resolve(
                    self.theme_manager.selected_theme
                ),
            )
        if identifier == "categories":
            return CategoriesPage()
        if identifier == "audit-logs":
            return AuditPage(self.database)
        if identifier == "hardware":
            return HardwarePage(self.database, self.hardware_monitor)
        if identifier == "settings":
            return SettingsPage(
                self.settings,
                self.database,
                self._on_theme_change,
                self._set_scale,
                self._set_density,
                self._set_sidebar_visible,
                self._set_inspector_visible,
                self._apply_editor_preferences,
                self._configure_hardware_monitor,
            )
        descriptions = {
            "favorites": "Favorites are available when catalog records are introduced.",
            "engagements": (
                "Authorized engagement documentation will be introduced in a later milestone."
            ),
            "research-vault": (
                "Restricted research is limited to non-executable metadata and "
                "defensive documentation."
            ),
        }
        icons = {"research-vault": "locked", "hardware": "data", "favorites": "favorite"}
        return PlaceholderPage(
            title,
            descriptions.get(identifier, "This view is not yet implemented."),
            icons.get(identifier, "document"),
        )

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        for title, shortcut, callback in (
            ("New sketch", QKeySequence.StandardKey.New, self._new_sketch),
            ("Open record", QKeySequence.StandardKey.Open, self._open_record),
            ("Save", QKeySequence.StandardKey.Save, self._save_current),
            ("Save all", QKeySequence("Ctrl+Shift+S"), self._save_all),
            ("Close tab", QKeySequence.StandardKey.Close, self._close_current_tab),
        ):
            action = QAction(title, self)
            if title == "Save all":
                action.setShortcuts([shortcut, QKeySequence("Meta+Shift+S")])
            else:
                action.setShortcut(shortcut)
            action.triggered.connect(callback)
            file_menu.addAction(action)
        file_menu.addSeparator()
        template_action = QAction("New from template", self)
        template_action.triggered.connect(self._new_from_template)
        file_menu.addAction(template_action)
        file_menu.addSeparator()
        close_all_action = QAction("Close all tabs", self)
        close_all_action.triggered.connect(self._close_all_tabs)
        file_menu.addAction(close_all_action)
        close_others_action = QAction("Close other tabs", self)
        close_others_action.triggered.connect(self._close_other_tabs)
        file_menu.addAction(close_others_action)
        file_menu.addSeparator()
        quit_action = QAction("Quit", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        edit_menu = self.menuBar().addMenu("&Edit")
        for title, shortcut, callback in (
            ("Undo", QKeySequence.StandardKey.Undo, self._editor_command("undo")),
            ("Redo", QKeySequence.StandardKey.Redo, self._editor_command("redo")),
            ("Cut", QKeySequence.StandardKey.Cut, self._editor_command("cut")),
            ("Copy", QKeySequence.StandardKey.Copy, self._editor_command("copy")),
            ("Paste", QKeySequence.StandardKey.Paste, self._editor_command("paste")),
            ("Select all", QKeySequence.StandardKey.SelectAll, self._editor_command("selectAll")),
        ):
            action = QAction(title, self)
            action.setShortcut(shortcut)
            action.triggered.connect(callback)
            edit_menu.addAction(action)
        edit_menu.addSeparator()
        for title, shortcut, callback in (
            ("Find", QKeySequence.StandardKey.Find, self._find_text),
            ("Replace", QKeySequence("Ctrl+H"), self._replace_text),
            ("Go to line", QKeySequence("Ctrl+G"), self._go_to_line),
        ):
            action = QAction(title, self)
            if title in {"Replace", "Go to line"}:
                action.setShortcuts(
                    [
                        shortcut,
                        QKeySequence("Meta+H" if title == "Replace" else "Meta+G"),
                    ]
                )
            else:
                action.setShortcut(shortcut)
            action.triggered.connect(callback)
            edit_menu.addAction(action)

        view_menu = self.menuBar().addMenu("&View")
        for index, (identifier, title, _icon) in enumerate(NAVIGATION_PAGES, start=1):
            action = QAction(title, self)
            action.setShortcut(QKeySequence(f"Alt+{index}"))
            action.triggered.connect(lambda _checked=False, key=identifier: self.navigate(key))
            view_menu.addAction(action)
        search_action = QAction("Focus library search", self)
        search_action.setShortcuts([QKeySequence("Ctrl+Shift+F"), QKeySequence("Meta+Shift+F")])
        search_action.triggered.connect(self._focus_library_search)
        view_menu.addSeparator()
        view_menu.addAction(search_action)
        history_action = QAction("Open Chronicle history", self)
        history_action.setShortcuts([QKeySequence("Ctrl+Shift+H"), QKeySequence("Meta+Shift+H")])
        history_action.triggered.connect(self._open_chronicle)
        view_menu.addAction(history_action)

    def _library_page(self) -> ScriptLibraryPage | None:
        page = self._pages.get("script-library")
        return page if isinstance(page, ScriptLibraryPage) else None

    def _new_sketch(self) -> None:
        page = self._library_page()
        if page is not None:
            self.navigate("script-library")
            page.new_record()

    def _new_from_template(self) -> None:
        page = self._library_page()
        if page is not None:
            self.navigate("script-library")
            page.new_from_template()

    def _open_record(self) -> None:
        page = self._library_page()
        if page is not None:
            self.navigate("script-library")
            page.open_selected()

    def _save_current(self) -> None:
        page = self._library_page()
        if page is not None:
            page.editor_workspace.save_current()

    def _save_all(self) -> None:
        page = self._library_page()
        if page is not None:
            page.editor_workspace.save_all()

    def _close_current_tab(self) -> None:
        page = self._library_page()
        if page is not None:
            page.editor_workspace.close_current_tab()

    def _close_all_tabs(self) -> None:
        page = self._library_page()
        if page is not None:
            page.editor_workspace.close_all_tabs()

    def _close_other_tabs(self) -> None:
        page = self._library_page()
        if page is not None:
            page.editor_workspace.close_other_tabs()

    def _editor_command(self, command: str) -> Callable[[], None]:
        def run() -> None:
            page = self._library_page()
            editor = page.editor_workspace.current_editor if page is not None else None
            if editor is not None:
                getattr(editor, command)()

        return run

    def _find_text(self) -> None:
        from PySide6.QtWidgets import QInputDialog, QMessageBox

        search, accepted = QInputDialog.getText(self, "Find", "Find text:")
        if not accepted or not search:
            return
        page = self._library_page()
        if page is not None and not page.editor_workspace.find_next(search):
            QMessageBox.information(self, "Find", "No matching text was found.")

    def _replace_text(self) -> None:
        from PySide6.QtWidgets import QInputDialog, QMessageBox

        search, accepted = QInputDialog.getText(self, "Replace", "Find text:")
        if not accepted or not search:
            return
        replacement, accepted = QInputDialog.getText(self, "Replace", "Replace with:")
        if not accepted:
            return
        page = self._library_page()
        if page is None:
            return
        count = page.editor_workspace.replace_all(search, replacement)
        if count == 0:
            QMessageBox.information(self, "Replace", "No matching text was found.")

    def _go_to_line(self) -> None:
        from PySide6.QtWidgets import QInputDialog, QMessageBox

        line, accepted = QInputDialog.getInt(self, "Go to line", "Line number:", 1, 1)
        if not accepted:
            return
        page = self._library_page()
        if page is not None and not page.editor_workspace.go_to_line(line):
            QMessageBox.information(self, "Go to line", "That line does not exist.")

    def _focus_library_search(self) -> None:
        page = self._library_page()
        if page is not None:
            self.navigate("script-library")
            page.search.setFocus()

    def _open_chronicle(self) -> None:
        page = self.stack.currentWidget()
        if isinstance(page, ResearchVaultPage):
            page.open_chronicle()
            return
        library = self._library_page()
        if library is not None:
            library.open_chronicle()

    def _open_research_record(self, identifier: str) -> None:
        self.navigate("research-vault")
        page = self._pages["research-vault"]
        if isinstance(page, ResearchVaultPage):
            page.open_record(identifier)

    def _apply_editor_preferences(self) -> None:
        page = self._library_page()
        if page is not None:
            page.apply_editor_preferences()

    def _configure_hardware_monitor(self, *, initial: bool = False) -> None:
        try:
            self._configure_hardware_notifications(
                self.settings.get("hardware.desktop_notifications") is True
            )
            self.hardware_monitor.set_persist_connection_history(
                self.settings.get("hardware.persist_connection_history", True) is True
            )
            interval = int(self.settings.get("hardware.discovery_interval_seconds", 30))
            self.hardware_monitor.start(
                automatic=self.settings.get("hardware.automatic_discovery") is True,
                interval_seconds=interval,
                discover_on_startup=initial
                and self.settings.get("hardware.discover_on_startup") is True,
            )
        except (TypeError, ValueError) as error:
            self.statusBar().showMessage(f"Hardware discovery settings are invalid: {error}")

    def _configure_hardware_notifications(self, enabled: bool) -> None:
        if not enabled:
            if self._tray_icon is not None:
                self._tray_icon.hide()
                self._tray_icon.deleteLater()
                self._tray_icon = None
            return
        if not QSystemTrayIcon.isSystemTrayAvailable() or not QSystemTrayIcon.supportsMessages():
            self.statusBar().showMessage("Desktop notifications are unavailable on this system.")
            return
        if self._tray_icon is None:
            self._tray_icon = QSystemTrayIcon(self.windowIcon(), self)
            self._tray_icon.setToolTip("SCARAB hardware notifications")
            self._tray_icon.show()

    def _hardware_scan_completed(self, result: HardwareScanResult) -> None:
        connected = sum(device.status.value == "connected" for device in result.snapshot.devices)
        source = "Simulated" if result.snapshot.simulated else "Observed"
        database_status = "Connected" if self.database.health_check() else "Unavailable"
        self.statusBar().showMessage(
            f"SCARAB {__version__}  |  Database: {database_status}  |  "
            f"Hardware: {source}, {connected} connected  |  Workspace: Local"
        )
        now = monotonic()
        if (
            self._tray_icon is not None
            and result.changed_inventory_ids
            and not result.snapshot.simulated
            and now - self._last_hardware_notification >= 10
        ):
            self._last_hardware_notification = now
            self._tray_icon.showMessage(
                "Hardware inventory changed",
                f"{len(result.changed_inventory_ids)} device record(s) changed.",
                QSystemTrayIcon.MessageIcon.Information,
                5_000,
            )

    def _on_theme_changed(self, theme_name: str) -> None:
        self._update_icon_colors(theme_name)
        self._apply_hardware_theme(ThemeName(theme_name))
        page = self._library_page()
        if page is not None:
            page.apply_theme(self.theme_manager.resolve(ThemeName(theme_name)))

    def _apply_hardware_theme(self, theme: ThemeName) -> None:
        page = self._pages.get("hardware")
        if isinstance(page, HardwarePage):
            page.apply_theme(self.theme_manager.resolve(theme))

    def _build_status_bar(self) -> QStatusBar:
        status = QStatusBar()
        database_status = "Connected" if self.database.health_check() else "Unavailable"
        status.showMessage(
            f"SCARAB {__version__}  |  Database: {database_status}  |  "
            "Hardware: Not connected  |  Workspace: Local"
        )
        status.setAccessibleName("Application status")
        return status

    def navigate(self, page_id: str) -> None:
        page = self._pages.get(page_id)
        if page is None:
            raise ValueError(f"Unknown navigation page: {page_id}")
        self.stack.setCurrentWidget(page)
        title = next(
            title for identifier, title, _icon in NAVIGATION_PAGES if identifier == page_id
        )
        self.workspace_context.setText(title)
        for identifier, button in self._nav_buttons.items():
            button.setChecked(identifier == page_id)
        self.settings.set("navigation.current_page", page_id)

    def _search_library(self) -> None:
        self.navigate("script-library")
        page = self._pages["script-library"]
        if isinstance(page, ScriptLibraryPage):
            page.search.setText(self.global_search.text())
            page.search.setFocus()

    def _set_scale(self, scale: int) -> None:
        self.settings.set("appearance.scale", scale)
        font = interface_font(round(TYPE_SIZES["body"] * scale / 100))
        app = QApplication.instance()
        if app is not None:
            app.setFont(font)

    def _set_density(self, density: str) -> None:
        self.settings.set("appearance.table_density", density)
        height = 28 if density == "compact" else 36
        for page in self._pages.values():
            table = getattr(page, "table", None)
            if table is not None:
                table.verticalHeader().setDefaultSectionSize(height)

    def _set_sidebar_visible(self, visible: bool) -> None:
        self.settings.set("appearance.sidebar_visible", visible)
        self.workspace.widget(0).setVisible(visible)

    def _set_inspector_visible(self, visible: bool) -> None:
        self.settings.set("appearance.inspector_visible", visible)
        page = self._pages.get("script-library")
        if isinstance(page, ScriptLibraryPage):
            page.inspector.setVisible(visible)

    def _restore_sidebar_state(self) -> None:
        visible = bool(self.settings.get("appearance.sidebar_visible", True))
        self.workspace.widget(0).setVisible(visible)

    def _update_icon_colors(self, theme_name: str) -> None:
        theme = ThemeName(theme_name)
        resolved = self.theme_manager.resolve(theme)
        color = theme_tokens(resolved)["icon-primary"]
        for identifier, button in self._nav_buttons.items():
            icon_name = next(icon for key, _title, icon in NAVIGATION_PAGES if key == identifier)
            button.setIcon(IconManager.icon(icon_name, color=color))
        settings_button = self.findChild(QPushButton, "openSettings")
        if settings_button is not None:
            settings_button.setIcon(IconManager.icon("settings", color=color))
        for empty_state in self.findChildren(EmptyState):
            empty_state.set_icon_color(color)

    def _restore_geometry(self) -> None:
        geometry = self._window_settings.value("geometry")
        state = self._window_settings.value("windowState")
        if geometry is not None:
            self.restoreGeometry(geometry)
        if state is not None:
            self.restoreState(state)

    def closeEvent(self, event: QCloseEvent) -> None:
        page = self._library_page()
        if page is not None and not page.prepare_close():
            event.ignore()
            return
        hardware_page = self._pages.get("hardware")
        if isinstance(hardware_page, HardwarePage) and not hardware_page.shutdown():
            QMessageBox.warning(
                self,
                "Serial session is still stopping",
                "Wait for the receive-only serial session to stop before closing SCARAB.",
            )
            event.ignore()
            return
        if not self.hardware_monitor.shutdown():
            QMessageBox.warning(
                self,
                "Hardware scan is still running",
                "Wait for the current hardware scan to stop before closing SCARAB.",
            )
            event.ignore()
            return
        self._window_settings.setValue("geometry", self.saveGeometry())
        self._window_settings.setValue("windowState", self.saveState())
        self._window_settings.sync()
        super().closeEvent(event)

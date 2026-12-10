"""Carbon-inspired QMainWindow application shell."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction, QCloseEvent, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from scarab import __version__
from scarab.constants import APP_DISPLAY_NAME, NAVIGATION_PAGES
from scarab.database.manager import DatabaseManager
from scarab.database.repositories import SettingsRepository
from scarab.ui.components import EmptyState, SectionHeading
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
        self._set_density(str(settings.get("appearance.table_density", "comfortable")))
        self.theme_manager.theme_changed.connect(self._update_icon_colors)
        self._update_icon_colors(self.theme_manager.selected_theme.value)
        self._restore_geometry()
        saved_page = str(settings.get("navigation.current_page", "overview"))
        self.navigate(saved_page if saved_page in self._pages else "overview")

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
            page = ScriptLibraryPage(self.settings)
            page.inspector.setVisible(bool(self.settings.get("appearance.inspector_visible", True)))
            return page
        if identifier == "categories":
            return CategoriesPage()
        if identifier == "audit-logs":
            return AuditPage(self.database)
        if identifier == "settings":
            return SettingsPage(
                self.settings,
                self.database,
                self._on_theme_change,
                self._set_scale,
                self._set_density,
                self._set_sidebar_visible,
                self._set_inspector_visible,
            )
        descriptions = {
            "favorites": "Favorites are available when catalog records are introduced.",
            "hardware": (
                "Device discovery is not implemented. SCARAB does not claim that "
                "hardware is connected."
            ),
            "engagements": (
                "Authorized engagement documentation will be introduced in a later milestone."
            ),
            "research-vault": (
                "Restricted research is limited to non-executable metadata and "
                "defensive documentation. "
                "No payload storage, execution, or deployment is implemented."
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
        quit_action = QAction("Quit", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)
        view_menu = self.menuBar().addMenu("&View")
        for index, (identifier, title, _icon) in enumerate(NAVIGATION_PAGES, start=1):
            action = QAction(title, self)
            action.setShortcut(QKeySequence(f"Alt+{index}"))
            action.triggered.connect(lambda _checked=False, key=identifier: self.navigate(key))
            view_menu.addAction(action)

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
        self.database.record_event("navigation", f"Opened {title}")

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
        self._window_settings.setValue("geometry", self.saveGeometry())
        self._window_settings.setValue("windowState", self.saveState())
        self._window_settings.sync()
        super().closeEvent(event)

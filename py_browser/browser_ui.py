import csv
import hashlib
import os
import queue
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QSettings,
    QThreadPool,
    QSize,
    QStandardPaths,
    QTimer,
    QUrl,
    Qt,
)
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDockWidget,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPlainTextEdit,
    QSizePolicy,
    QStyle,
    QTabWidget,
    QToolBar,
    QToolButton,
)
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView

from .browser_ui_dialogs import ProxySettingsDialog, WireGuardDialog
from .history_store import (
    HISTORY_CSV_PATH,
    load_history_csv,
    save_history_csv,
)
from .browser_ui_pages import (
    HOME_URL,
    BrowserPage,
    HistoryTab,
    LibrarySidebar,
    START_PAGE_URL,
    UrlResearchTab,
    UrlResearchResult,
    _ResearchWorker,
    _ResearchWorkerSignals,
    _start_page_cards,
    connection_error_html,
    start_page_html,
    target_for_image_search,
    target_for_input,
)
from .browser_ui_theme import BROWSER_STYLESHEET, create_browser_palette
from .proxy import validate_proxy_ip_override, validate_proxy_url
from .proxy_list import ProxyProfile, load_proxy_list
from .proxy_router import ProxyRouter, find_working_proxy
from .wireguard_proxy import WireGuardProxy


__all__ = [
    "BrowserWindow",
    "BrowserPage",
    "HistoryTab",
    "LibrarySidebar",
    "ProxySettingsDialog",
    "WireGuardDialog",
    "UrlResearchTab",
    "UrlResearchResult",
    "HOME_URL",
    "START_PAGE_URL",
    "_ResearchWorker",
    "_ResearchWorkerSignals",
    "_start_page_cards",
    "connection_error_html",
    "run_browser",
    "start_page_html",
    "target_for_image_search",
    "target_for_input",
]


class BrowserWindow(QMainWindow):
    def __init__(
        self,
        proxy_router: ProxyRouter,
        proxy_url: str,
        proxy_ip: str = "",
        proxy_list_path: str = "",
        proxy_list_index: int = -1,
    ) -> None:
        super().__init__()
        self.proxy_url = proxy_url
        self.proxy_ip = proxy_ip
        self.proxy_list_path = proxy_list_path
        self.proxy_list_index = proxy_list_index
        self.proxy_router = proxy_router
        self.wireguard_proxy: WireGuardProxy | None = None
        self.wireguard_dialog: WireGuardDialog | None = None
        self.proxy_route_blocked = bool(proxy_list_path)
        self.settings = QSettings("PyBrowser", "PyBrowser")
        self.history_storage_error = False

        self.setWindowTitle("Py Browser")
        self.resize(1280, 820)
        self.setStyleSheet(BROWSER_STYLESHEET)

        self.tabs = QTabWidget(self)
        self.tabs.setObjectName("browserTabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(True)
        self.tabs.setTabsClosable(True)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setElideMode(Qt.TextElideMode.ElideRight)
        self.history_tab: HistoryTab | None = None
        self.research_tab: UrlResearchTab | None = None
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.update_address_bar)
        self.setCentralWidget(self.tabs)
        new_tab_button = QToolButton(self)
        new_tab_button.setObjectName("newTabButton")
        new_tab_button.setText("+")
        new_tab_button.setToolTip("New tab")
        new_tab_button.clicked.connect(lambda: self.add_tab(START_PAGE_URL))
        self.tabs.setCornerWidget(new_tab_button, Qt.Corner.TopRightCorner)

        toolbar = QToolBar("Navigation", self)
        toolbar.setObjectName("navigationToolbar")
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(18, 18))
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(toolbar)
        self._add_page_action(toolbar, "Back", QWebEnginePage.WebAction.Back)
        self._add_page_action(toolbar, "Forward", QWebEnginePage.WebAction.Forward)
        self._add_page_action(toolbar, "Reload", QWebEnginePage.WebAction.Reload)
        toolbar.addSeparator()
        self._add_action(
            toolbar,
            "Home",
            lambda: self.navigate_to(START_PAGE_URL),
            QStyle.StandardPixmap.SP_DirHomeIcon,
        )

        self.address_bar = QLineEdit(self)
        self.address_bar.setObjectName("addressBar")
        self.address_bar.setClearButtonEnabled(True)
        self.address_bar.setMinimumWidth(300)
        self.address_bar.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.address_bar.setPlaceholderText("Search or enter an address")
        self.address_bar.returnPressed.connect(self.navigate)
        toolbar.addWidget(self.address_bar)

        toolbar.addSeparator()
        self._add_action(
            toolbar,
            "Go",
            self.navigate,
            QStyle.StandardPixmap.SP_ArrowForward,
        )
        self._add_action(
            toolbar,
            "Images",
            self.search_images,
            QStyle.StandardPixmap.SP_DesktopIcon,
        )
        self._add_action(
            toolbar,
            "Bookmark",
            self.add_bookmark,
            QStyle.StandardPixmap.SP_DialogSaveButton,
        )
        self._add_action(
            toolbar,
            "History",
            self.open_history_tab,
            QStyle.StandardPixmap.SP_FileDialogDetailedView,
        )
        self._add_action(
            toolbar,
            "Research",
            self.open_research_tab,
            QStyle.StandardPixmap.SP_FileDialogInfoView,
        )
        self._add_action(
            toolbar,
            "Library",
            self.toggle_library_sidebar,
            QStyle.StandardPixmap.SP_DirOpenIcon,
        )
        toolbar.addSeparator()
        self.wireguard_action = self._add_action(
            toolbar,
            "WireGuard",
            self.open_wireguard_dialog,
            QStyle.StandardPixmap.SP_ComputerIcon,
        )
        self.wireguard_action.setToolTip("Configure the browser-only WireGuard tunnel")
        self._add_action(
            toolbar,
            "Proxy",
            self.show_proxy_settings,
            QStyle.StandardPixmap.SP_ComputerIcon,
        )

        self.proxy_log = QPlainTextEdit(self)
        self.proxy_log.setReadOnly(True)
        self.proxy_log.setMaximumBlockCount(1000)
        self.proxy_log_dock = QDockWidget("Proxy log", self)
        self.proxy_log_dock.setObjectName("proxyLogDock")
        self.proxy_log_dock.setWidget(self.proxy_log)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.proxy_log_dock)
        self.proxy_log_dock.hide()

        self.library_sidebar = LibrarySidebar(self)
        self.library_sidebar.url_requested.connect(self.add_tab)
        self.library_dock = QDockWidget("Library", self)
        self.library_dock.setObjectName("libraryDock")
        self.library_dock.setWidget(self.library_sidebar)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.library_dock)
        self.library_dock.hide()
        self.library_dock.visibilityChanged.connect(self.on_library_visibility_changed)

        view_menu = self.menuBar().addMenu("View")
        view_menu.addAction(self.proxy_log_dock.toggleViewAction())
        view_menu.addAction(self.library_dock.toggleViewAction())

        self.bookmarks_toolbar = QToolBar("Bookmarks", self)
        self.bookmarks_toolbar.setObjectName("bookmarksToolbar")
        self.bookmarks_toolbar.setMovable(False)
        self.addToolBar(self.bookmarks_toolbar)

        self.bookmarks_menu = self.menuBar().addMenu("Bookmarks")
        self.bookmarks_menu.aboutToShow.connect(self.populate_bookmarks_menu)
        file_menu = self.menuBar().addMenu("File")
        self._add_menu_action(
            file_menu,
            "New tab",
            lambda: self.add_tab(START_PAGE_URL),
        )
        self._add_menu_action(file_menu, "Close tab", self.close_current_tab)
        self._add_menu_action(file_menu, "Quit", self.close)
        tools_menu = self.menuBar().addMenu("Tools")
        self._add_menu_action(
            tools_menu,
            "Research current page",
            self.open_research_tab,
        )

        self.status_label = QLabel(self.proxy_status_text(), self)
        self.status_label.setObjectName("proxyStatus")
        self.statusBar().addPermanentWidget(self.status_label)
        self.progress = QProgressBar(self)
        self.progress.setMaximumWidth(110)
        self.progress.setMaximumHeight(14)
        self.progress.hide()
        self.statusBar().addPermanentWidget(self.progress)

        self.profile = QWebEngineProfile.defaultProfile()
        # Some sites reject QtWebEngine's product token despite its Chromium base.
        user_agent = self.profile.httpUserAgent()
        self.profile.setHttpUserAgent(
            re.sub(r"\s+QtWebEngine/\S+", "", user_agent, count=1)
        )
        self.profile.downloadRequested.connect(self.handle_download)
        self.requested_urls: dict[QWebEngineView, str] = {}
        self.failed_urls: dict[QWebEngineView, str] = {}
        self.showing_error_pages: set[QWebEngineView] = set()
        self.start_page_views: set[QWebEngineView] = set()
        self.research_request_id = 0
        self.research_workers: set[_ResearchWorker] = set()
        self.proxy_scan_results: queue.Queue[
            tuple[int, str, int | None]
        ] = queue.Queue()
        self.proxy_scan_generation = 0
        self.proxy_scan_in_progress = False
        self.proxy_scan_cancel = threading.Event()
        self.proxy_scan_pending_profiles: list[ProxyProfile] | None = None
        self.proxy_scan_profiles: list[ProxyProfile] = []
        self.proxy_scan_ip_overrides: list[str] = []
        self.proxy_file_signature = self.proxy_file_fingerprint()
        self.proxy_scan_timer = QTimer(self)
        self.proxy_scan_timer.setInterval(100)
        self.proxy_scan_timer.timeout.connect(self.process_proxy_scan_results)
        self.proxy_scan_timer.start()
        self.proxy_file_timer = QTimer(self)
        self.proxy_file_timer.setInterval(1500)
        self.proxy_file_timer.timeout.connect(self.check_proxy_file_updates)
        self.proxy_file_timer.start()
        self.wireguard_monitor = QTimer(self)
        self.wireguard_monitor.setInterval(1000)
        self.wireguard_monitor.timeout.connect(self.check_wireguard_process)
        self.add_tab(START_PAGE_URL)
        self.refresh_bookmarks_toolbar()
        if self.proxy_list_path:
            self.start_proxy_scan()
        else:
            self.append_proxy_log(
                f"Proxy routing is set to {self.proxy_url or 'direct connection'}."
            )

    def closeEvent(self, event) -> None:
        self._stop_proxy_scan()
        self.wireguard_monitor.stop()
        if self.wireguard_proxy is not None:
            try:
                self.wireguard_proxy.close()
            except (OSError, RuntimeError) as exc:
                QMessageBox.warning(
                    self,
                    "Could not stop WireGuard",
                    f"Stop the WireGuard helper before closing the browser: {exc}",
                )
                event.ignore()
                return
            self.wireguard_proxy = None
        super().closeEvent(event)



    def _add_page_action(self, toolbar, label, action_type) -> None:
        icons = {
            "Back": QStyle.StandardPixmap.SP_ArrowBack,
            "Forward": QStyle.StandardPixmap.SP_ArrowForward,
            "Reload": QStyle.StandardPixmap.SP_BrowserReload,
        }
        action = QAction(self.style().standardIcon(icons[label]), label, self)
        action.setToolTip(label)
        action.triggered.connect(
            lambda checked=False, selected=action_type: self.reload_or_act(selected)
        )
        toolbar.addAction(action)

    def reload_or_act(self, action_type) -> None:
        view = self.current_view()
        if view is None:
            return
        if action_type == QWebEnginePage.WebAction.Reload and view in self.failed_urls:
            self.navigate_to(self.failed_urls[view])
            return
        view.triggerPageAction(action_type)

    def _add_action(
        self,
        toolbar,
        label,
        callback,
        icon: QStyle.StandardPixmap | None = None,
    ) -> QAction:
        action = (
            QAction(self.style().standardIcon(icon), label, self)
            if icon is not None
            else QAction(label, self)
        )
        action.setToolTip(label)
        action.triggered.connect(lambda checked=False: callback())
        toolbar.addAction(action)
        return action

    def _add_menu_action(self, menu, label, callback) -> None:
        action = QAction(label, self)
        action.triggered.connect(lambda checked=False: callback())
        menu.addAction(action)

    def current_view(self) -> QWebEngineView | None:
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, QWebEngineView) else None

    def add_tab(self, url: str) -> QWebEngineView:
        view = QWebEngineView(self)
        page = BrowserPage(
            self.profile,
            view,
            lambda url="about:blank": self.add_tab(url),
        )
        view.setPage(page)
        is_start_page = url == START_PAGE_URL
        if is_start_page:
            self.start_page_views.add(view)
        index = self.tabs.addTab(view, "New tab")
        self.tabs.setCurrentIndex(index)
        page.iconChanged.connect(
            lambda icon, browser=view: self.set_tab_icon(browser, icon)
        )
        self.requested_urls[view] = url
        view.urlChanged.connect(
            lambda changed, browser=view: self.on_url_changed(browser, changed)
        )
        view.titleChanged.connect(
            lambda title, browser=view: self.on_title_changed(browser, title)
        )
        view.loadProgress.connect(self.on_load_progress)
        view.loadFinished.connect(self.on_load_finished)
        if is_start_page:
            self.render_start_page(view)
        else:
            view.setUrl(QUrl(url))
        return view

    def set_tab_icon(self, view: QWebEngineView, icon) -> None:
        index = self.tabs.indexOf(view)
        if index >= 0:
            self.tabs.setTabIcon(index, icon)

    def render_start_page(self, view: QWebEngineView) -> None:
        view.setHtml(
            start_page_html(
                self.load_entries("bookmarks"),
                self.load_entries("history"),
            ),
            QUrl("about:blank"),
        )

    def refresh_start_pages(self) -> None:
        for view in tuple(self.start_page_views):
            if self.tabs.indexOf(view) >= 0:
                self.render_start_page(view)

    def show_start_page(self, view: QWebEngineView) -> None:
        view.stop()
        self.start_page_views.add(view)
        self.requested_urls[view] = START_PAGE_URL
        self.failed_urls.pop(view, None)
        self.showing_error_pages.discard(view)
        index = self.tabs.indexOf(view)
        if index >= 0:
            self.tabs.setTabText(index, "New tab")
            self.tabs.setTabToolTip(index, "New tab")
        if index == self.tabs.currentIndex():
            self.address_bar.clear()
            self.setWindowTitle("New tab - Py Browser")
        self.render_start_page(view)

    def close_tab(self, index: int) -> None:
        if self.tabs.count() == 1:
            view = self.current_view()
            if view is not None:
                self.navigate_to(START_PAGE_URL)
                return
            widget = self.tabs.widget(index)
            if widget is self.history_tab:
                self.history_tab = None
            elif widget is self.research_tab:
                self.research_tab = None
                self.research_request_id += 1
            self.tabs.removeTab(index)
            if widget is not None:
                widget.deleteLater()
            self.add_tab(START_PAGE_URL)
            return
        widget = self.tabs.widget(index)
        if isinstance(widget, QWebEngineView):
            self.requested_urls.pop(widget, None)
            self.failed_urls.pop(widget, None)
            self.showing_error_pages.discard(widget)
            self.start_page_views.discard(widget)
        elif widget is self.history_tab:
            self.history_tab = None
        elif widget is self.research_tab:
            self.research_tab = None
            self.research_request_id += 1
        self.tabs.removeTab(index)
        if widget is not None:
            widget.deleteLater()

    def close_current_tab(self) -> None:
        if self.tabs.count():
            self.close_tab(self.tabs.currentIndex())

    def navigate(self) -> None:
        view = self.current_view()
        if view is not None:
            self.navigate_to(target_for_input(self.address_bar.text()))
        elif self.tabs.currentWidget() in (self.history_tab, self.research_tab):
            self.add_tab(target_for_input(self.address_bar.text()))

    def search_images(self) -> None:
        view = self.current_view()
        target = target_for_image_search(self.address_bar.text())
        if view is not None:
            self.navigate_to(target)
        elif self.tabs.currentWidget() in (self.history_tab, self.research_tab):
            self.add_tab(target)

    def navigate_to(self, target: str) -> None:
        view = self.current_view()
        if view is not None:
            if target == START_PAGE_URL:
                self.show_start_page(view)
                return
            self.requested_urls[view] = target
            self.failed_urls.pop(view, None)
            view.setUrl(QUrl(target))
        elif self.tabs.currentWidget() in (self.history_tab, self.research_tab):
            self.add_tab(target)

    def on_url_changed(self, view: QWebEngineView, url: QUrl) -> None:
        index = self.tabs.indexOf(view)
        if view in self.start_page_views:
            if url.scheme() in {"http", "https"}:
                self.start_page_views.discard(view)
            else:
                if index == self.tabs.currentIndex():
                    self.address_bar.clear()
                return
        if url.scheme() in {"http", "https"}:
            self.requested_urls[view] = url.toString()
            self.failed_urls.pop(view, None)
        if index == self.tabs.currentIndex() and (
            url.scheme() in {"http", "https", "file"}
            or view not in self.failed_urls
        ):
            self.address_bar.setText(url.toString())
        if url.scheme() in {"http", "https"}:
            self.record_visit(url.toString(), view.title())

    def on_title_changed(self, view: QWebEngineView, title: str) -> None:
        index = self.tabs.indexOf(view)
        if index < 0:
            return
        display_title = "New tab" if view in self.start_page_views else title.strip()
        display_title = display_title or "New tab"
        self.tabs.setTabText(index, display_title[:28])
        self.tabs.setTabToolTip(index, display_title)
        if index == self.tabs.currentIndex():
            self.setWindowTitle(f"{display_title} - Py Browser")
        if view.url().scheme() in {"http", "https"}:
            self.record_visit(view.url().toString(), title)

    def update_address_bar(self, _index: int) -> None:
        view = self.current_view()
        if view is None:
            if self.tabs.currentWidget() is self.history_tab:
                self.address_bar.clear()
                self.setWindowTitle("History - Py Browser")
            elif self.tabs.currentWidget() is self.research_tab:
                self.address_bar.clear()
                self.setWindowTitle("Site research - Py Browser")
            return
        if view in self.start_page_views:
            self.address_bar.clear()
            self.setWindowTitle("New tab - Py Browser")
            return
        self.address_bar.setText(self.failed_urls.get(view, view.url().toString()))
        title = view.title().strip() or "New tab"
        self.setWindowTitle(f"{title} - Py Browser")

    def on_load_progress(self, progress: int) -> None:
        self.progress.setValue(progress)
        self.progress.setVisible(progress < 100)
        if progress < 100:
            self.statusBar().showMessage(f"Loading {progress}%")
        else:
            self.statusBar().clearMessage()

    def on_load_finished(self, succeeded: bool) -> None:
        self.progress.hide()
        view = self.sender()
        if not isinstance(view, QWebEngineView):
            return
        if view in self.start_page_views:
            return
        if view in self.showing_error_pages:
            self.showing_error_pages.discard(view)
            return
        if succeeded:
            self.failed_urls.pop(view, None)
            return

        target = self.requested_urls.get(view, view.url().toString())
        self.failed_urls[view] = target
        self.showing_error_pages.add(view)
        view.setHtml(
            connection_error_html(
                target,
                bool(self.proxy_url or self.wireguard_proxy),
                self.proxy_url.lower().startswith("https://"),
                self.proxy_route_blocked,
            ),
            QUrl("about:blank"),
        )
        self.statusBar().showMessage(
            "Page failed to load. Check the connection or proxy settings.", 6000
        )

    def proxy_status_text(self) -> str:
        if self.wireguard_proxy is not None:
            return "Proxy: WireGuard (browser only)"
        return f"Proxy: {self.proxy_url or 'Direct'}"

    def append_proxy_log(self, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.proxy_log.appendPlainText(f"[{timestamp}] {message}")

    def proxy_file_fingerprint(self) -> bytes | None:
        if not self.proxy_list_path:
            return None
        try:
            contents = Path(self.proxy_list_path).read_bytes()
        except OSError:
            return None
        return hashlib.sha256(contents).digest()

    def start_proxy_scan(
        self,
        profiles: list[ProxyProfile] | None = None,
    ) -> None:
        if not self.proxy_list_path or self.wireguard_proxy is not None:
            return
        if profiles is None:
            try:
                profiles = load_proxy_list(self.proxy_list_path)
            except ValueError as exc:
                self.append_proxy_log(f"Could not read proxy list: {exc}")
                self._stop_proxy_scan()
                self.status_label.setText("Waiting for a valid proxy list")
                QMessageBox.warning(self, "Could not read proxy list", str(exc))
                return

        if self.proxy_scan_in_progress:
            self.append_proxy_log(
                "Proxy list changed during a scan; queued an updated scan."
            )
            self.proxy_scan_pending_profiles = profiles
            self.proxy_scan_cancel.set()
            self.status_label.setText("Proxy list changed; checking the current proxy")
            return
        self._launch_proxy_scan(profiles)

    def _launch_proxy_scan(self, profiles: list[ProxyProfile]) -> None:
        self.proxy_scan_generation += 1
        generation = self.proxy_scan_generation
        self.proxy_scan_cancel = threading.Event()
        self.proxy_scan_in_progress = True
        self.proxy_scan_profiles = list(profiles)
        self.append_proxy_log(
            f"Checking {len(profiles)} proxies from "
            f"{os.path.basename(self.proxy_list_path) or 'proxy list'}."
        )
        self.proxy_scan_ip_overrides = [
            self.proxy_ip
            if index == self.proxy_list_index
            and profile.proxy_url == self.proxy_url
            and profile.proxy_url.lower().startswith("https://")
            else ""
            for index, profile in enumerate(profiles)
        ]
        self.status_label.setText(f"Checking proxies: 0/{len(profiles)}")
        worker = threading.Thread(
            target=self._check_proxy_profiles,
            args=(
                generation,
                self.proxy_scan_profiles,
                self.proxy_scan_ip_overrides,
                self.proxy_scan_cancel,
                self.proxy_scan_results,
                self.proxy_list_index
                if 0 <= self.proxy_list_index < len(self.proxy_scan_profiles)
                else 0,
            ),
            name="Py Browser proxy health check",
            daemon=True,
        )
        try:
            worker.start()
        except RuntimeError as exc:
            self.proxy_scan_in_progress = False
            self.status_label.setText("Could not start proxy checks")
            QMessageBox.warning(self, "Could not check proxies", str(exc))

    @staticmethod
    def _check_proxy_profiles(
        generation: int,
        profiles: list[ProxyProfile],
        proxy_ip_overrides: list[str],
        cancel: threading.Event,
        results: queue.Queue[tuple[int, str, int | None]],
        start_index: int,
    ) -> None:
        state, index = find_working_proxy(
            profiles,
            proxy_ip_overrides,
            cancel,
            lambda count: results.put((generation, "progress", count)),
            start_index=start_index,
            on_check=lambda index, working: results.put(
                (
                    generation,
                    "proxy-ok" if working else "proxy-failed",
                    index,
                )
            ),
        )
        results.put((generation, state, index))

    def process_proxy_scan_results(self) -> None:
        while True:
            try:
                generation, state, value = self.proxy_scan_results.get_nowait()
            except queue.Empty:
                return
            if generation != self.proxy_scan_generation:
                continue
            if state in {"proxy-ok", "proxy-failed"} and value is not None:
                if 0 <= value < len(self.proxy_scan_profiles):
                    profile = self.proxy_scan_profiles[value]
                    outcome = "passed" if state == "proxy-ok" else "failed"
                    self.append_proxy_log(
                        f"Proxy {profile.label}: {outcome} HTTPS health check."
                    )
                continue
            if state == "progress":
                self.status_label.setText(
                    f"Checking proxies: {value}/{len(self.proxy_scan_profiles)}"
                )
                continue

            self.proxy_scan_in_progress = False
            pending_profiles = self.proxy_scan_pending_profiles
            self.proxy_scan_pending_profiles = None
            if pending_profiles is not None:
                self._launch_proxy_scan(pending_profiles)
                continue
            if state == "cancelled":
                self.append_proxy_log("Proxy scan cancelled.")
                continue
            if state == "found" and value is not None:
                self.apply_working_proxy(value)
            elif state == "none":
                self.append_proxy_log("No working proxy found in this scan.")
                self.status_label.setText(
                    "No working proxy — waiting for proxy list changes"
                )
                self.statusBar().showMessage(
                    "No working proxy found. Waiting for the proxy list to change."
                )
                file_name = os.path.basename(self.proxy_list_path) or "proxy list"
                QMessageBox.warning(
                    self,
                    "No working proxies",
                    f"None of the {len(self.proxy_scan_profiles)} proxies in "
                    f"{file_name} could load the HTTPS health check. The browser "
                    "will stay open, keep proxy routing enabled, and retry when "
                    "the list changes. It will not fall back to direct mode.",
                )

    def apply_working_proxy(self, index: int) -> None:
        profile = self.proxy_scan_profiles[index]
        proxy_ip = self.proxy_scan_ip_overrides[index]
        self.append_proxy_log(f"Using proxy {profile.label}.")
        try:
            self.proxy_router.set_proxy(profile, proxy_ip)
        except (OSError, ValueError) as exc:
            self.append_proxy_log(f"Could not apply proxy {profile.label}: {exc}")
            self.status_label.setText("Could not apply the working proxy")
            QMessageBox.warning(self, "Could not apply proxy", str(exc))
            return

        self.proxy_url = profile.proxy_url
        self.proxy_ip = proxy_ip
        self.proxy_list_index = index
        self.proxy_route_blocked = False
        self.settings.setValue("proxy_url", self.proxy_url)
        self.settings.setValue("proxy_ip", self.proxy_ip)
        self.settings.setValue("proxy_list_path", self.proxy_list_path)
        self.settings.setValue("proxy_list_index", index)
        self.status_label.setText(self.proxy_status_text())
        self.statusBar().showMessage("Connected through a working proxy.", 5000)
        self.reload_tabs()

    def check_proxy_file_updates(self) -> None:
        if not self.proxy_list_path:
            return
        fingerprint = self.proxy_file_fingerprint()
        if fingerprint == self.proxy_file_signature:
            return
        self.proxy_file_signature = fingerprint
        if self.wireguard_proxy is not None:
            self.append_proxy_log(
                "Proxy list changed; it will be rescanned after WireGuard disconnects."
            )
            return
        self.append_proxy_log("Proxy list file changed; blocking traffic during rescan.")
        self.proxy_router.set_blocked()
        self.proxy_route_blocked = True
        if fingerprint is None:
            self.append_proxy_log("Proxy list file is missing; waiting for it to return.")
            self._stop_proxy_scan()
            self.status_label.setText("Proxy list not found — waiting for it to return")
            QMessageBox.warning(
                self,
                "Proxy list not found",
                "The selected proxy list is missing. The browser will keep "
                "running and check again when the file is restored.",
            )
            return
        try:
            profiles = load_proxy_list(self.proxy_list_path)
        except ValueError as exc:
            self.append_proxy_log(f"Could not read updated proxy list: {exc}")
            self._stop_proxy_scan()
            self.status_label.setText("Waiting for a valid proxy list")
            QMessageBox.warning(self, "Could not read proxy list", str(exc))
            return
        self.start_proxy_scan(profiles)

    def _stop_proxy_scan(self) -> None:
        self.proxy_scan_cancel.set()
        self.proxy_scan_generation += 1
        self.proxy_scan_in_progress = False
        self.proxy_scan_pending_profiles = None

    def open_wireguard_dialog(self) -> None:
        config_path = str(self.settings.value("wireguard_config_path", ""))
        executable_path = str(self.settings.value("wireproxy_path", ""))
        if not executable_path:
            executable_path = shutil.which("wireproxy") or ""
        dialog = WireGuardDialog(
            config_path,
            executable_path,
            self.wireguard_proxy is not None,
            self,
        )
        self.wireguard_dialog = dialog
        dialog.connect_requested.connect(self.connect_wireguard)
        dialog.disconnect_requested.connect(self.disconnect_wireguard)
        try:
            dialog.exec()
        finally:
            self.wireguard_dialog = None

    def connect_wireguard(self, config_path: str, executable_path: str) -> None:
        if self.wireguard_proxy is not None:
            return
        helper = WireGuardProxy(executable_path, config_path)
        self._stop_proxy_scan()
        try:
            local_proxy_url = helper.start()
            self.proxy_router.set_proxy(
                ProxyProfile(local_proxy_url, None, None, 0)
            )
        except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
            try:
                helper.close()
            except (OSError, RuntimeError) as cleanup_error:
                self.append_proxy_log(
                    f"Could not clean up WireGuard helper: {cleanup_error}"
                )
            if self.proxy_list_path:
                self.proxy_router.set_blocked()
                self.proxy_route_blocked = True
                self.start_proxy_scan()
            self.append_proxy_log(f"Could not start WireGuard: {exc}")
            if self.wireguard_dialog is not None:
                self.wireguard_dialog.set_status(
                    f"Could not connect: {exc}", "error"
                )
            QMessageBox.warning(self, "Could not start WireGuard", str(exc))
            return

        self.wireguard_proxy = helper
        self.proxy_route_blocked = False
        self.settings.setValue("wireguard_config_path", config_path)
        self.settings.setValue("wireproxy_path", executable_path)
        self.wireguard_monitor.start()
        self.status_label.setText(self.proxy_status_text())
        if self.wireguard_dialog is not None:
            self.wireguard_dialog.set_connection_state(
                True,
                "wireproxy is running. Browser traffic uses its local SOCKS5 listener.",
            )
        self.append_proxy_log(
            "WireGuard userspace tunnel started; browser traffic uses its local SOCKS5 proxy."
        )
        self.reload_tabs()

    def disconnect_wireguard(self) -> None:
        helper = self.wireguard_proxy
        if helper is None:
            return
        self.wireguard_monitor.stop()
        try:
            helper.close()
        except (OSError, RuntimeError) as exc:
            self.wireguard_monitor.start()
            self.append_proxy_log(f"Could not stop WireGuard helper: {exc}")
            if self.wireguard_dialog is not None:
                self.wireguard_dialog.set_status(
                    f"Could not disconnect: {exc}", "error"
                )
            QMessageBox.warning(self, "Could not stop WireGuard", str(exc))
            return

        self.wireguard_proxy = None
        try:
            if self.proxy_list_path:
                self.proxy_router.set_blocked()
                self.proxy_route_blocked = True
            else:
                profile = (
                    ProxyProfile(self.proxy_url, None, None, 0)
                    if self.proxy_url
                    else None
                )
                self.proxy_router.set_proxy(profile, self.proxy_ip)
                self.proxy_route_blocked = False
        except (OSError, ValueError) as exc:
            self.proxy_router.set_blocked()
            self.proxy_route_blocked = True
            self.status_label.setText("Proxy route could not be restored")
            if self.wireguard_dialog is not None:
                message = (
                    "Disconnected, but the browser proxy route could not be restored."
                )
                self.wireguard_dialog.set_connection_state(False, message)
                self.wireguard_dialog.set_status(message, "error")
            QMessageBox.warning(self, "Could not restore proxy", str(exc))
            return

        self.status_label.setText(self.proxy_status_text())
        if self.wireguard_dialog is not None:
            self.wireguard_dialog.set_connection_state(
                False, "Disconnected. The browser proxy configuration was restored."
            )
        self.append_proxy_log("WireGuard disconnected.")
        self.reload_tabs()
        if self.proxy_list_path:
            self.start_proxy_scan()

    def check_wireguard_process(self) -> None:
        helper = self.wireguard_proxy
        if helper is None or helper.process is None:
            self.wireguard_monitor.stop()
            return
        exit_code = helper.process.poll()
        if exit_code is None:
            return
        self.wireguard_monitor.stop()
        self.status_label.setText("WireGuard stopped; browser proxy may be unavailable")
        self.append_proxy_log(
            f"wireproxy exited with code {exit_code}; browser traffic remains "
            "routed through the local proxy and will not fall back to direct."
        )
        if self.wireguard_dialog is not None:
            self.wireguard_dialog.set_status(
                f"wireproxy exited with code {exit_code}; browser traffic may be unavailable.",
                "error",
            )

    def show_proxy_settings(self) -> None:
        if self.wireguard_proxy is not None:
            QMessageBox.information(
                self,
                "WireGuard is connected",
                "Disconnect WireGuard before changing proxy settings.",
            )
            return
        dialog = ProxySettingsDialog(
            self.proxy_url,
            self.proxy_ip,
            self.proxy_list_path,
            self.proxy_list_index,
            self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        try:
            new_proxy = dialog.proxy_url()
            new_profile = dialog.selected_profile()
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid proxy list", str(exc))
            return
        new_proxy_ip = dialog.proxy_ip()
        new_proxy_list_path = dialog.proxy_list_path()
        new_proxy_list_index = dialog.selected_profile_index()
        if new_proxy:
            try:
                validate_proxy_url(new_proxy)
            except ValueError as exc:
                QMessageBox.warning(self, "Invalid proxy", str(exc))
                return
        try:
            validate_proxy_ip_override(new_proxy, new_proxy_ip)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid proxy IP override", str(exc))
            return

        if (
            new_proxy == self.proxy_url
            and new_proxy_ip == self.proxy_ip
            and new_proxy_list_path == self.proxy_list_path
            and new_proxy_list_index == self.proxy_list_index
            and not dialog.proxy_file_reloaded
        ):
            return

        if new_profile is None and new_proxy:
            new_profile = ProxyProfile(new_proxy, None, None, 0)
        try:
            if new_proxy_list_path:
                self.proxy_router.set_blocked()
                self.proxy_route_blocked = True
            else:
                self.proxy_router.set_proxy(new_profile, new_proxy_ip)
                self.proxy_route_blocked = False
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not change proxy", str(exc))
            return

        self.settings.setValue("proxy_url", new_proxy)
        self.settings.setValue("proxy_ip", new_proxy_ip)
        self.settings.setValue("proxy_list_path", new_proxy_list_path)
        self.settings.setValue(
            "proxy_list_index",
            -1 if new_proxy_list_index is None else new_proxy_list_index,
        )
        self.proxy_url = new_proxy
        self.proxy_ip = new_proxy_ip
        self.proxy_list_path = new_proxy_list_path
        self.proxy_list_index = (
            -1 if new_proxy_list_index is None else new_proxy_list_index
        )
        self.proxy_file_signature = self.proxy_file_fingerprint()
        self.status_label.setText(self.proxy_status_text())
        self.reload_tabs()
        if self.proxy_list_path:
            self.start_proxy_scan()
        else:
            self._stop_proxy_scan()

    def reload_tabs(self) -> None:
        for index in range(self.tabs.count()):
            view = self.tabs.widget(index)
            if not isinstance(view, QWebEngineView):
                continue
            if view in self.start_page_views:
                self.render_start_page(view)
                continue
            failed_target = self.failed_urls.pop(view, None)
            if failed_target:
                self.showing_error_pages.discard(view)
                self.requested_urls[view] = failed_target
                view.setUrl(QUrl(failed_target))
            elif view.url().scheme() in {"http", "https"}:
                view.reload()
            else:
                requested = QUrl(self.requested_urls.get(view, ""))
                if requested.scheme() in {"http", "https"}:
                    view.setUrl(requested)

    def load_entries(self, name: str) -> list[dict[str, str]]:
        if name != "history":
            return self._load_settings_entries(name)

        if HISTORY_CSV_PATH.exists():
            try:
                entries = load_history_csv()
            except (OSError, UnicodeError, csv.Error, ValueError) as exc:
                self.history_storage_error = True
                self.statusBar().showMessage(
                    f"Could not load browser history from {HISTORY_CSV_PATH}: {exc}",
                    10000,
                )
                return []
            self.history_storage_error = False
            return entries

        entries = self._load_settings_entries(name)
        if entries:
            try:
                save_history_csv(entries)
            except (OSError, UnicodeError, csv.Error, ValueError) as exc:
                self.history_storage_error = True
                self.statusBar().showMessage(
                    f"Could not migrate browser history to {HISTORY_CSV_PATH}: {exc}",
                    10000,
                )
                return entries
            self.settings.remove(name)
            self.settings.sync()
        self.history_storage_error = False
        return entries

    def _load_settings_entries(self, name: str) -> list[dict[str, str]]:
        count = self.settings.beginReadArray(name)
        entries = []
        for index in range(count):
            self.settings.setArrayIndex(index)
            entries.append(
                {
                    "title": self.settings.value("title", ""),
                    "url": self.settings.value("url", ""),
                }
            )
        self.settings.endArray()
        return entries

    def save_entries(self, name: str, entries: list[dict[str, str]]) -> None:
        if name == "history":
            try:
                save_history_csv(entries)
            except (OSError, UnicodeError, csv.Error, ValueError) as exc:
                self.history_storage_error = True
                self.statusBar().showMessage(
                    f"Could not save browser history to {HISTORY_CSV_PATH}: {exc}",
                    10000,
                )
                return
            self.history_storage_error = False
            self.settings.remove(name)
            self.settings.sync()
            return

        self.settings.beginWriteArray(name, len(entries))
        for index, entry in enumerate(entries):
            self.settings.setArrayIndex(index)
            self.settings.setValue("title", entry["title"])
            self.settings.setValue("url", entry["url"])
        self.settings.endArray()
        self.settings.sync()

    def record_visit(self, url: str, title: str) -> None:
        history = self.load_entries("history")
        if self.history_storage_error:
            return
        if history and history[0]["url"] == url:
            history[0]["title"] = title or url
        else:
            history.insert(0, {"title": title or url, "url": url})
        self.save_entries("history", history[:100])
        self.refresh_history_tab()
        self.refresh_library()
        self.refresh_start_pages()

    def add_bookmark(self) -> None:
        view = self.current_view()
        if view is None or view.url().scheme() not in {"http", "https"}:
            self.statusBar().showMessage("Only web pages can be bookmarked.", 4000)
            return

        url = view.url().toString()
        bookmarks = self.load_entries("bookmarks")
        if any(bookmark["url"] == url for bookmark in bookmarks):
            self.statusBar().showMessage("This page is already bookmarked.", 3000)
            return
        bookmarks.insert(0, {"title": view.title() or url, "url": url})
        self.save_entries("bookmarks", bookmarks)
        self.refresh_bookmarks_toolbar()
        self.refresh_library()
        self.refresh_start_pages()
        self.statusBar().showMessage("Bookmark added.", 3000)

    def refresh_bookmarks_toolbar(self) -> None:
        self.bookmarks_toolbar.clear()
        bookmarks = self.load_entries("bookmarks")
        for bookmark in bookmarks[:8]:
            self._add_action(
                self.bookmarks_toolbar,
                bookmark["title"][:24] or bookmark["url"],
                lambda target=bookmark["url"]: self.add_tab(target),
            )
        self.bookmarks_toolbar.setVisible(bool(bookmarks))

    def populate_bookmarks_menu(self) -> None:
        self.bookmarks_menu.clear()
        bookmarks = self.load_entries("bookmarks")
        if not bookmarks:
            self.bookmarks_menu.addAction("No bookmarks yet").setEnabled(False)
            return
        for bookmark in bookmarks:
            self._add_menu_action(
                self.bookmarks_menu,
                bookmark["title"] or bookmark["url"],
                lambda target=bookmark["url"]: self.add_tab(target),
            )
        self.bookmarks_menu.addSeparator()
        self._add_menu_action(
            self.bookmarks_menu, "Clear bookmarks", self.clear_bookmarks
        )

    def clear_bookmarks(self) -> None:
        answer = QMessageBox.question(
            self,
            "Clear bookmarks",
            "Remove all saved bookmarks?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.save_entries("bookmarks", [])
        self.refresh_bookmarks_toolbar()
        self.refresh_library()
        self.refresh_start_pages()

    def open_history_tab(self) -> None:
        if self.history_tab is None or self.tabs.indexOf(self.history_tab) < 0:
            self.history_tab = HistoryTab(self)
            self.history_tab.history_requested.connect(self.add_tab)
            self.history_tab.clear_requested.connect(self.clear_history)
            index = self.tabs.addTab(self.history_tab, "History")
        else:
            index = self.tabs.indexOf(self.history_tab)
        self.refresh_history_tab()
        self.tabs.setCurrentIndex(index)

    def open_research_tab(self) -> None:
        target = None
        view = self.current_view()
        if view is not None and view.url().scheme() in {"http", "https"}:
            target = view.url().toString()
        if self.research_tab is None or self.tabs.indexOf(self.research_tab) < 0:
            self.research_tab = UrlResearchTab(self)
            self.research_tab.research_requested.connect(self.run_url_research)
            self.research_tab.source_requested.connect(self.add_tab)
            index = self.tabs.addTab(self.research_tab, "Research")
        else:
            index = self.tabs.indexOf(self.research_tab)
        if target:
            self.research_tab.set_target(target)
        self.tabs.setCurrentIndex(index)

    def run_url_research(self, target: str) -> None:
        if self.research_tab is None:
            return
        self.research_request_id += 1
        request_id = self.research_request_id
        self.research_tab.begin_research()
        worker = _ResearchWorker(
            request_id,
            target,
            self.proxy_router.local_proxy_url,
        )
        worker.signals.completed.connect(self._on_research_completed)
        self.research_workers.add(worker)
        QThreadPool.globalInstance().start(worker)

    def _on_research_completed(
        self,
        worker: _ResearchWorker,
        request_id: int,
        result: object,
        error: str,
    ) -> None:
        self.research_workers.discard(worker)
        if (
            request_id != self.research_request_id
            or self.research_tab is None
            or self.tabs.indexOf(self.research_tab) < 0
        ):
            return
        if isinstance(result, UrlResearchResult):
            self.research_tab.show_result(result)
        else:
            self.research_tab.show_error(error or "Research did not return a result.")

    def toggle_library_sidebar(self) -> None:
        if self.library_dock.isVisible():
            self.library_dock.hide()
        else:
            self.refresh_library()
            self.library_dock.show()

    def on_library_visibility_changed(self, visible: bool) -> None:
        if visible:
            self.refresh_library()

    def refresh_library(self) -> None:
        self.library_sidebar.set_entries(
            self.load_entries("bookmarks"),
            self.load_entries("history"),
        )

    def refresh_history_tab(self) -> None:
        if self.history_tab is not None:
            self.history_tab.set_entries(self.load_entries("history"))

    def clear_history(self) -> None:
        answer = QMessageBox.question(
            self,
            "Clear history",
            "Remove all saved browsing history?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.save_entries("history", [])
        self.refresh_history_tab()
        self.refresh_library()
        self.refresh_start_pages()

    def handle_download(self, download) -> None:
        downloads_dir = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DownloadLocation
        )
        suggested_path = os.path.join(downloads_dir, download.suggestedFileName())
        file_path, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "Save download",
            suggested_path,
        )
        if not file_path:
            download.cancel()
            return
        download.setDownloadDirectory(os.path.dirname(file_path))
        download.setDownloadFileName(os.path.basename(file_path))
        download.accept()
        download.stateChanged.connect(
            lambda _state, item=download: self.on_download_state_changed(item)
        )
        self.statusBar().showMessage(f"Downloading {os.path.basename(file_path)}")

    def on_download_state_changed(self, download) -> None:
        state = download.state()
        if state == download.DownloadState.Completed:
            self.statusBar().showMessage("Download complete.", 5000)
        elif state == download.DownloadState.Cancelled:
            self.statusBar().showMessage("Download cancelled.", 4000)
        elif state == download.DownloadState.DownloadInterrupted:
            self.statusBar().showMessage(
                f"Download failed: {download.interruptReasonString()}", 7000
            )

def run_browser(
    proxy_router: ProxyRouter,
    proxy_url: str,
    proxy_ip: str = "",
    proxy_list_path: str = "",
    proxy_list_index: int = -1,
) -> int:
    app = QApplication([])
    app.setApplicationName("Py Browser")
    app.setOrganizationName("PyBrowser")
    app.setStyle("Fusion")
    app.setPalette(create_browser_palette())
    window = BrowserWindow(
        proxy_router,
        proxy_url,
        proxy_ip,
        proxy_list_path,
        proxy_list_index,
    )
    window.show()
    return app.exec()

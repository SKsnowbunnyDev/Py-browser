import hashlib
import html
import os
import queue
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QSettings, QStandardPaths, QTimer, QUrl, Qt
from PySide6.QtGui import QAction, QColor, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView

from proxy import validate_proxy_ip_override, validate_proxy_url
from proxy_list import ProxyProfile, load_proxy_list
from proxy_router import ProxyRouter, find_working_proxy
HOME_URL = "https://duckduckgo.com"


def target_for_input(text: str) -> str:
    value = text.strip()
    if not value:
        return HOME_URL

    lowered = value.lower()
    if lowered.startswith(("http://", "https://", "file://", "about:")):
        return value
    if any(character.isspace() for character in value) or (
        "." not in value
        and not lowered.startswith(("localhost", "127.0.0.1", "[::1]"))
    ):
        return f"https://duckduckgo.com/?q={quote(value)}"
    return f"https://{value}"


def connection_error_html(
    target: str,
    proxy_configured: bool,
    https_proxy: bool = False,
    proxy_waiting: bool = False,
) -> str:
    escaped_target = html.escape(target, quote=True)
    if proxy_waiting:
        message = (
            "The browser is waiting for a working proxy. It will not connect "
            "directly and will retry when the proxy list changes."
        )
    elif https_proxy:
        message = (
            "The TLS certificate was rejected. Verify that the HTTPS proxy URL "
            "uses the hostname covered by its certificate; don't disable "
            "certificate checks."
        )
    elif proxy_configured:
        message = (
            "The configured proxy could not be reached. Check that the proxy "
            "service is running, or open Proxy settings to change it."
        )
    else:
        message = "Check your internet connection, then try the page again."
    return f"""
        <!doctype html>
        <html>
          <head>
            <meta charset="utf-8">
            <meta name="color-scheme" content="light">
            <style>
              body {{ margin: 0; background: #f3f5f8; color: #202938;
                     font: 16px 'Segoe UI', sans-serif; }}
              main {{ max-width: 620px; margin: 12vh auto; padding: 36px;
                      background: white; border: 1px solid #e0e5ed;
                      border-radius: 16px; box-shadow: 0 12px 36px #17203312; }}
              .tag {{ color: #56657a; font-size: 13px; font-weight: 600;
                      text-transform: uppercase; letter-spacing: .08em; }}
              h1 {{ margin: 12px 0; font-size: 28px; }}
              p {{ color: #526176; line-height: 1.6; }}
              .url {{ overflow-wrap: anywhere; font-size: 13px; }}
              a {{ display: inline-block; margin-top: 12px; padding: 10px 18px;
                   border-radius: 9px; background: #2563eb; color: white;
                   text-decoration: none; font-weight: 600; }}
              a:hover {{ background: #1d4ed8; }}
            </style>
          </head>
          <body><main>
            <div class="tag">Py Browser</div>
            <h1>Couldn't load this page</h1>
            <p>{html.escape(message)}</p>
            <p class="url">{escaped_target}</p>
            <a href="{escaped_target}">Try again</a>
          </main></body>
        </html>
    """


class ProxySettingsDialog(QDialog):
    def __init__(
        self,
        proxy_url: str,
        proxy_ip: str,
        proxy_list_path: str = "",
        proxy_list_index: int = -1,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Proxy settings")
        self.setMinimumWidth(440)
        self.proxy_profiles: list[ProxyProfile] = []
        self.loaded_proxy_file_path = ""
        self.proxy_file_reloaded = False

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Browser proxy URL"))
        self.proxy_input = QLineEdit(proxy_url, self)
        self.proxy_input.setPlaceholderText(
            "Leave blank for direct, or enter socks5://127.0.0.1:9050"
        )
        layout.addWidget(self.proxy_input)
        layout.addWidget(QLabel("HTTPS proxy IPv4 override (optional)"))
        self.proxy_ip_input = QLineEdit(proxy_ip, self)
        self.proxy_ip_input.setPlaceholderText("Example: 203.0.113.10")
        layout.addWidget(self.proxy_ip_input)

        layout.addWidget(QLabel("Proxy list file (one proxy per line)"))
        file_row = QHBoxLayout()
        self.proxy_file_input = QLineEdit(proxy_list_path, self)
        self.proxy_file_input.setPlaceholderText("Select a .txt proxy list")
        file_row.addWidget(self.proxy_file_input)
        browse_button = QPushButton("Browse…", self)
        browse_button.clicked.connect(self.browse_proxy_file)
        file_row.addWidget(browse_button)
        load_button = QPushButton("Load", self)
        load_button.clicked.connect(
            lambda checked=False: self.load_proxy_file(user_initiated=True)
        )
        file_row.addWidget(load_button)
        layout.addLayout(file_row)

        self.profile_combo = QComboBox(self)
        self.profile_combo.addItem("Use manual proxy URL", None)
        self.profile_combo.currentIndexChanged.connect(
            self.on_profile_selection_changed
        )
        layout.addWidget(self.profile_combo)
        if proxy_list_path:
            self.load_proxy_file(proxy_list_index)

        layout.addWidget(
            QLabel(
                "Use a proxy service that is already running. Changes apply "
                "without restarting; open tabs reload through the new proxy. "
                "When a list is selected, the browser checks entries in order "
                "and watches the file if none work. "
                "An IP override maps the URL's "
                "hostname to this address in the browser only; TLS still "
                "validates the hostname. Use only a mapping confirmed by your "
                "provider. Proxy-list credentials are read from the file and "
                "kept in memory; the file itself contains plaintext passwords. "
                "SOCKS5 authentication is unencrypted between the browser and "
                "the upstream SOCKS5 proxy. Lines in host:port:user:password "
                "format default to HTTP; prefix them with https:// or socks5:// "
                "to select another proxy type. "
                "This does not create a VPN tunnel."
            )
        )

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def browse_proxy_file(self) -> None:
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Open proxy list",
            self.proxy_file_input.text() or os.path.abspath("proxy.txt"),
            "Proxy lists (*.txt *.lst *.conf);;All files (*)",
        )
        if not path:
            return
        self.proxy_file_input.setText(path)
        self.load_proxy_file(user_initiated=True)

    def load_proxy_file(
        self,
        selected_index: int | None = None,
        user_initiated: bool = False,
    ) -> None:
        path = self.proxy_file_input.text().strip()
        try:
            profiles = load_proxy_list(path)
        except ValueError as exc:
            QMessageBox.warning(self, "Could not load proxy list", str(exc))
            return

        self.proxy_profiles = profiles
        self.loaded_proxy_file_path = path
        self.proxy_file_reloaded = self.proxy_file_reloaded or user_initiated
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        self.profile_combo.addItem("Use manual proxy URL", None)
        for index, profile in enumerate(profiles):
            self.profile_combo.addItem(profile.label, index)
        if selected_index is not None and 0 <= selected_index < len(profiles):
            self.profile_combo.setCurrentIndex(selected_index + 1)
        elif user_initiated:
            self.profile_combo.setCurrentIndex(1)
        else:
            self.profile_combo.setCurrentIndex(0)
        self.profile_combo.blockSignals(False)
        self.on_profile_selection_changed(self.profile_combo.currentIndex())

    def on_profile_selection_changed(self, _index: int) -> None:
        selected_index = self.selected_profile_index()
        uses_file_profile = selected_index is not None
        self.proxy_input.setEnabled(not uses_file_profile)
        if selected_index is not None and selected_index < len(self.proxy_profiles):
            profile = self.proxy_profiles[selected_index]
            if self.proxy_input.text().strip() != profile.proxy_url:
                self.proxy_ip_input.clear()
                self.proxy_input.setText(profile.proxy_url)

    def selected_profile_index(self) -> int | None:
        index = self.profile_combo.currentData()
        return index if isinstance(index, int) else None

    def proxy_list_path(self) -> str:
        if self.selected_profile_index() is None:
            return ""
        return self.proxy_file_input.text().strip()

    def proxy_url(self) -> str:
        profile_index = self.selected_profile_index()
        if profile_index is not None:
            if self.loaded_proxy_file_path != self.proxy_file_input.text().strip():
                raise ValueError("Load the changed proxy-list file before saving.")
            if profile_index >= len(self.proxy_profiles):
                raise ValueError("The selected proxy profile is no longer available.")
            return self.proxy_profiles[profile_index].proxy_url
        return self.proxy_input.text().strip()

    def selected_profile(self) -> ProxyProfile | None:
        profile_index = self.selected_profile_index()
        if profile_index is None:
            return None
        if self.loaded_proxy_file_path != self.proxy_file_input.text().strip():
            raise ValueError("Load the changed proxy-list file before saving.")
        if profile_index >= len(self.proxy_profiles):
            raise ValueError("The selected proxy profile is no longer available.")
        return self.proxy_profiles[profile_index]

    def proxy_ip(self) -> str:
        return self.proxy_ip_input.text().strip()


class BrowserPage(QWebEnginePage):
    def __init__(self, profile, parent, create_tab) -> None:
        super().__init__(profile, parent)
        self.create_tab = create_tab

    def createWindow(self, _window_type):
        view = self.create_tab("about:blank")
        return view.page()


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
        self.proxy_route_blocked = bool(proxy_list_path)
        self.settings = QSettings("PyBrowser", "PyBrowser")

        self.setWindowTitle("Py Browser")
        self.resize(1280, 820)
        self.setStyleSheet(
            """
            QMainWindow, QDialog { background: #f3f5f8; color: #202938; }
            QMenuBar, QToolBar, QStatusBar { background: #ffffff; color: #202938; }
            QMenuBar::item { color: #202938; padding: 7px 12px; }
            QMenuBar::item:selected, QMenu::item:selected { background: #e8efff; }
            QMenu { background: #ffffff; color: #202938; border: 1px solid #d5dbe5; }
            QMenu::item { color: #202938; padding: 7px 28px 7px 14px; }
            QToolBar { border: 0; spacing: 6px; padding: 8px; }
            QToolButton { color: #263449; background: transparent; padding: 7px 9px;
                          border: 0; border-radius: 7px; }
            QToolButton:hover { background: #edf2fa; }
            QLineEdit { color: #202938; background: #f5f7fa;
                        selection-color: #ffffff; selection-background-color: #2563eb;
                        border: 1px solid #d5dbe5; border-radius: 12px;
                        padding: 8px 12px; }
            QLineEdit:focus { border: 1px solid #4f83ee; background: #ffffff; }
            QTabWidget::pane { border: 0; background: white; }
            QTabBar { color: #526176; background: #e8ebf0; }
            QTabBar::tab { color: #526176; background: #e8ebf0;
                           padding: 9px 16px; margin-right: 2px; }
            QTabBar::tab:selected { color: #202938; background: white; }
            QLabel { color: #263449; }
            QPushButton { color: #202938; background: #ffffff; padding: 7px 14px;
                          border: 1px solid #d5dbe5; border-radius: 7px; }
            QPushButton:hover { background: #edf2fa; }
            """
        )

        self.tabs = QTabWidget(self)
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(True)
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.update_address_bar)
        self.setCentralWidget(self.tabs)

        toolbar = QToolBar("Navigation", self)
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        self._add_page_action(toolbar, "Back", QWebEnginePage.WebAction.Back)
        self._add_page_action(toolbar, "Forward", QWebEnginePage.WebAction.Forward)
        self._add_page_action(toolbar, "Reload", QWebEnginePage.WebAction.Reload)
        self._add_action(toolbar, "Home", lambda: self.navigate_to(HOME_URL))

        self.address_bar = QLineEdit(self)
        self.address_bar.setClearButtonEnabled(True)
        self.address_bar.setMinimumWidth(300)
        self.address_bar.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        self.address_bar.setPlaceholderText("Search or enter an address")
        self.address_bar.returnPressed.connect(self.navigate)
        toolbar.addWidget(self.address_bar)

        self._add_action(toolbar, "Go", self.navigate)
        self._add_action(toolbar, "New tab", lambda: self.add_tab(HOME_URL))
        self._add_action(toolbar, "Bookmark", self.add_bookmark)
        self._add_action(toolbar, "Proxy", self.show_proxy_settings)

        self.proxy_log = QPlainTextEdit(self)
        self.proxy_log.setReadOnly(True)
        self.proxy_log.setMaximumBlockCount(1000)
        self.proxy_log_dock = QDockWidget("Proxy log", self)
        self.proxy_log_dock.setObjectName("proxyLogDock")
        self.proxy_log_dock.setWidget(self.proxy_log)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.proxy_log_dock)
        self.proxy_log_dock.hide()
        view_menu = self.menuBar().addMenu("View")
        view_menu.addAction(self.proxy_log_dock.toggleViewAction())

        self.bookmarks_toolbar = QToolBar("Bookmarks", self)
        self.bookmarks_toolbar.setMovable(False)
        self.addToolBar(self.bookmarks_toolbar)

        self.bookmarks_menu = self.menuBar().addMenu("Bookmarks")
        self.bookmarks_menu.aboutToShow.connect(self.populate_bookmarks_menu)
        self.history_menu = self.menuBar().addMenu("History")
        self.history_menu.aboutToShow.connect(self.populate_history_menu)
        file_menu = self.menuBar().addMenu("File")
        self._add_menu_action(file_menu, "New tab", lambda: self.add_tab(HOME_URL))
        self._add_menu_action(file_menu, "Close tab", self.close_current_tab)
        self._add_menu_action(file_menu, "Quit", self.close)

        self.status_label = QLabel(self.proxy_status_text(), self)
        self.statusBar().addPermanentWidget(self.status_label)
        self.progress = QProgressBar(self)
        self.progress.setMaximumWidth(110)
        self.progress.setMaximumHeight(14)
        self.progress.hide()
        self.statusBar().addPermanentWidget(self.progress)

        self.profile = QWebEngineProfile.defaultProfile()
        self.profile.downloadRequested.connect(self.handle_download)
        self.requested_urls: dict[QWebEngineView, str] = {}
        self.failed_urls: dict[QWebEngineView, str] = {}
        self.showing_error_pages: set[QWebEngineView] = set()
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
        self.add_tab(HOME_URL)
        self.refresh_bookmarks_toolbar()
        if self.proxy_list_path:
            self.start_proxy_scan()
        else:
            self.append_proxy_log(
                f"Proxy routing is set to {self.proxy_url or 'direct connection'}."
            )

    def closeEvent(self, event) -> None:
        self._stop_proxy_scan()
        super().closeEvent(event)

    def _add_page_action(self, toolbar, label, action_type) -> None:
        action = QAction(label, self)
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

    def _add_action(self, toolbar, label, callback) -> None:
        action = QAction(label, self)
        action.triggered.connect(lambda checked=False: callback())
        toolbar.addAction(action)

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
            lambda: self.add_tab("about:blank"),
        )
        view.setPage(page)
        index = self.tabs.addTab(view, "New tab")
        self.tabs.setCurrentIndex(index)
        self.requested_urls[view] = url
        view.urlChanged.connect(
            lambda changed, browser=view: self.on_url_changed(browser, changed)
        )
        view.titleChanged.connect(
            lambda title, browser=view: self.on_title_changed(browser, title)
        )
        view.loadProgress.connect(self.on_load_progress)
        view.loadFinished.connect(self.on_load_finished)
        view.setUrl(QUrl(url))
        return view

    def close_tab(self, index: int) -> None:
        if self.tabs.count() == 1:
            view = self.current_view()
            if view is not None:
                view.setUrl(QUrl(HOME_URL))
            return
        widget = self.tabs.widget(index)
        if isinstance(widget, QWebEngineView):
            self.requested_urls.pop(widget, None)
            self.failed_urls.pop(widget, None)
            self.showing_error_pages.discard(widget)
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

    def navigate_to(self, target: str) -> None:
        view = self.current_view()
        if view is not None:
            self.requested_urls[view] = target
            self.failed_urls.pop(view, None)
            view.setUrl(QUrl(target))

    def on_url_changed(self, view: QWebEngineView, url: QUrl) -> None:
        index = self.tabs.indexOf(view)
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
        display_title = title.strip() or "New tab"
        self.tabs.setTabText(index, display_title[:28])
        if index == self.tabs.currentIndex():
            self.setWindowTitle(f"{display_title} - Py Browser")

    def update_address_bar(self, _index: int) -> None:
        view = self.current_view()
        if view is None:
            return
        self.address_bar.setText(
            self.failed_urls.get(view, view.url().toString())
        )
        title = view.title().strip() or "Py Browser"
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
                bool(self.proxy_url),
                self.proxy_url.lower().startswith("https://"),
                self.proxy_route_blocked,
            ),
            QUrl("about:blank"),
        )
        self.statusBar().showMessage(
            "Page failed to load. Check the connection or proxy settings.", 6000
        )

    def proxy_status_text(self) -> str:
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
        if not self.proxy_list_path:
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

    def show_proxy_settings(self) -> None:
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
        self.settings.beginWriteArray(name, len(entries))
        for index, entry in enumerate(entries):
            self.settings.setArrayIndex(index)
            self.settings.setValue("title", entry["title"])
            self.settings.setValue("url", entry["url"])
        self.settings.endArray()
        self.settings.sync()

    def record_visit(self, url: str, title: str) -> None:
        history = self.load_entries("history")
        if history and history[0]["url"] == url:
            history[0]["title"] = title or url
        else:
            history.insert(0, {"title": title or url, "url": url})
        self.save_entries("history", history[:100])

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
        self.statusBar().showMessage("Bookmark added.", 3000)

    def refresh_bookmarks_toolbar(self) -> None:
        self.bookmarks_toolbar.clear()
        for bookmark in self.load_entries("bookmarks")[:8]:
            self._add_action(
                self.bookmarks_toolbar,
                bookmark["title"][:24] or bookmark["url"],
                lambda target=bookmark["url"]: self.add_tab(target),
            )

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

    def populate_history_menu(self) -> None:
        self.history_menu.clear()
        history = self.load_entries("history")
        if not history:
            self.history_menu.addAction("No history yet").setEnabled(False)
            return
        for item in history[:30]:
            self._add_menu_action(
                self.history_menu,
                item["title"] or item["url"],
                lambda target=item["url"]: self.add_tab(target),
            )
        self.history_menu.addSeparator()
        self._add_menu_action(self.history_menu, "Clear history", self.clear_history)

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
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#f3f5f8"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#202938"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#f5f7fa"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#202938"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#202938"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#2563eb"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    app.setPalette(palette)
    window = BrowserWindow(
        proxy_router,
        proxy_url,
        proxy_ip,
        proxy_list_path,
        proxy_list_index,
    )
    window.show()
    return app.exec()

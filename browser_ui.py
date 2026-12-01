import html
import os
from urllib.parse import quote

from PySide6.QtCore import QSettings, QStandardPaths, QUrl
from PySide6.QtGui import QAction, QColor, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView

from proxy import build_proxy_host_resolver_rule, validate_proxy_url
from proxy_list import ProxyProfile, load_proxy_list

RESTART_EXIT_CODE = 23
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
) -> str:
    escaped_target = html.escape(target, quote=True)
    if https_proxy:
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

        layout.addWidget(QLabel("Proxy list file (one URL per line)"))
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
                "Use a proxy service that is already running. Changing this "
                "setting restarts the browser. An IP override maps the URL's "
                "hostname to this address in the browser only; TLS still "
                "validates the hostname. Use only a mapping confirmed by your "
                "provider. Proxy-list credentials are read from the file and "
                "kept in memory; the file itself contains plaintext passwords. "
                "SOCKS5 authentication is unencrypted between the browser and "
                "the upstream SOCKS5 proxy. "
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

    def proxy_ip(self) -> str:
        return self.proxy_ip_input.text().strip()

class BrowserPage(QWebEnginePage):
    def __init__(
        self,
        profile,
        parent,
        create_tab,
        proxy_username: str | None = None,
        proxy_password: str | None = None,
    ) -> None:
        super().__init__(profile, parent)
        self.create_tab = create_tab
        self.proxy_username = proxy_username
        self.proxy_password = proxy_password
        self.proxyAuthenticationRequired.connect(
            self.provide_proxy_credentials
        )

    def createWindow(self, _window_type):
        view = self.create_tab("about:blank")
        return view.page()

    def provide_proxy_credentials(self, _url, authenticator, _proxy_host) -> None:
        if self.proxy_username is None or self.proxy_password is None:
            return
        authenticator.setUser(self.proxy_username)
        authenticator.setPassword(self.proxy_password)


class BrowserWindow(QMainWindow):
    def __init__(
        self,
        proxy_url: str,
        proxy_ip: str = "",
        proxy_username: str | None = None,
        proxy_password: str | None = None,
        proxy_list_path: str = "",
        proxy_list_index: int = -1,
    ) -> None:
        super().__init__()
        self.proxy_url = proxy_url
        self.proxy_ip = proxy_ip
        self.proxy_username = proxy_username
        self.proxy_password = proxy_password
        self.proxy_list_path = proxy_list_path
        self.proxy_list_index = proxy_list_index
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
        self.add_tab(HOME_URL)
        self.refresh_bookmarks_toolbar()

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
            self.proxy_username,
            self.proxy_password,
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
            ),
            QUrl("about:blank"),
        )
        self.statusBar().showMessage(
            "Page failed to load. Check the connection or proxy settings.", 6000
        )

    def proxy_status_text(self) -> str:
        return f"Proxy: {self.proxy_url or 'Direct'}"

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
            build_proxy_host_resolver_rule(new_proxy, new_proxy_ip)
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
        answer = QMessageBox.question(
            self,
            "Restart to apply proxy",
            "The browser must restart to change its proxy. Restart now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        self.settings.setValue("proxy_url", new_proxy)
        self.settings.setValue("proxy_ip", new_proxy_ip)
        self.settings.setValue("proxy_list_path", new_proxy_list_path)
        self.settings.setValue(
            "proxy_list_index",
            -1 if new_proxy_list_index is None else new_proxy_list_index,
        )
        QApplication.exit(RESTART_EXIT_CODE)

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
    proxy_url: str,
    proxy_ip: str = "",
    proxy_username: str | None = None,
    proxy_password: str | None = None,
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
        proxy_url,
        proxy_ip,
        proxy_username,
        proxy_password,
        proxy_list_path,
        proxy_list_index,
    )
    window.show()
    return app.exec()

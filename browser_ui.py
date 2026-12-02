import hashlib
import html
import os
import queue
import shutil
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

from PySide6.QtCore import (
    QObject,
    QRunnable,
    QSettings,
    QSize,
    QStandardPaths,
    QThreadPool,
    QTimer,
    QUrl,
    Qt,
    Signal,
)
from PySide6.QtGui import QAction, QColor, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView

from proxy import validate_proxy_ip_override, validate_proxy_url
from proxy_list import ProxyProfile, load_proxy_list
from proxy_router import ProxyRouter, find_working_proxy
from url_research import (
    ResearchInputError,
    UrlResearchResult,
    public_source_urls,
    research_url,
)
from wireguard_proxy import WireGuardProxy
HOME_URL = "https://duckduckgo.com"
START_PAGE_URL = "about:pybrowser"


def target_for_input(text: str) -> str:
    value = text.strip()
    if not value:
        return START_PAGE_URL

    lowered = value.lower()
    if lowered.startswith(("http://", "https://", "file://", "about:")):
        return value
    if any(character.isspace() for character in value) or (
        "." not in value
        and not lowered.startswith(("localhost", "127.0.0.1", "[::1]"))
    ):
        return f"https://duckduckgo.com/?q={quote(value)}"
    return f"https://{value}"


def _start_page_cards(
    entries: list[dict[str, str]],
    empty_message: str,
) -> str:
    cards = []
    for entry in entries[:8]:
        target = entry["url"]
        try:
            parsed = urlsplit(target)
            hostname = parsed.hostname
        except ValueError:
            continue
        if (
            parsed.scheme not in {"http", "https"}
            or not hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            continue
        title = html.escape(entry["title"] or target)
        url = html.escape(target, quote=True)
        hostname = html.escape(hostname)
        cards.append(
            f'<a class="card" href="{url}">'
            f'<span class="card-title">{title}</span>'
            f'<span class="card-url">{hostname}</span></a>'
        )
    if cards:
        return "".join(cards)
    return f'<p class="empty">{html.escape(empty_message)}</p>'


def start_page_html(
    bookmarks: list[dict[str, str]],
    recent_pages: list[dict[str, str]],
) -> str:
    shortcut_cards = _start_page_cards(bookmarks, "Bookmark a page to add a shortcut.")
    recent_cards = _start_page_cards(recent_pages, "Your recent pages will show up here.")
    return f"""
        <!doctype html>
        <html>
          <head>
            <meta charset="utf-8">
            <meta name="color-scheme" content="dark">
            <title>New tab</title>
            <style>
              * {{ box-sizing: border-box; }}
              body {{ margin: 0; min-height: 100vh; background: #0b1120;
                     color: #e2e8f0; font: 16px 'Segoe UI', sans-serif; }}
              main {{ width: min(900px, calc(100% - 40px)); margin: 0 auto;
                      padding: 9vh 0 64px; }}
              .brand {{ color: #a78bfa; font-size: 13px; font-weight: 700;
                        letter-spacing: .12em; text-transform: uppercase; }}
              h1 {{ margin: 10px 0 8px; color: #f8fafc; font-size: clamp(32px, 5vw, 44px);
                    letter-spacing: -.03em; }}
              .welcome {{ margin: 0 0 30px; color: #94a3b8; font-size: 17px; }}
              form {{ display: flex; gap: 10px; padding: 8px;
                      background: #151f30; border: 1px solid #334155;
                      border-radius: 16px; box-shadow: 0 16px 44px #02061788; }}
              form:focus-within {{ border-color: #60a5fa;
                                   box-shadow: 0 16px 44px #02061788, 0 0 0 3px #3b82f61a; }}
              input {{ flex: 1; min-width: 0; padding: 12px 14px; color: #f8fafc;
                       background: transparent; border: 0; outline: 0;
                       font: inherit; }}
              button {{ padding: 0 20px; color: #0b1120; background: #a78bfa;
                        border: 0; border-radius: 10px; font: inherit;
                        font-weight: 700; cursor: pointer; }}
              button:hover {{ background: #c4b5fd; }}
              section {{ margin-top: 38px; }}
              h2 {{ margin: 0 0 14px; color: #cbd5e1; font-size: 15px;
                    font-weight: 650; }}
              .grid {{ display: grid; grid-template-columns:
                       repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; }}
              .card {{ display: flex; min-height: 72px; flex-direction: column;
                       justify-content: center; gap: 7px; padding: 14px 16px;
                       color: #e2e8f0; background: #111827;
                       border: 1px solid #263449; border-radius: 12px;
                       text-decoration: none; transition: background .15s,
                       border-color .15s, transform .15s; }}
              .card:hover {{ background: #1b273a; border-color: #7c6bb1;
                             transform: translateY(-1px); }}
              .card-title {{ overflow: hidden; font-weight: 600;
                             text-overflow: ellipsis; white-space: nowrap; }}
              .card-url, .empty {{ color: #94a3b8; font-size: 13px; }}
            </style>
          </head>
          <body><main>
            <div class="brand">Py Browser</div>
            <h1>Where to next?</h1>
            <p class="welcome">Search the web or pick up where you left off.</p>
            <form action="{HOME_URL}/" method="get">
              <input name="q" type="search" placeholder="Search or enter an address"
                     aria-label="Search the web" autofocus>
              <button type="submit">Search</button>
            </form>
            <section><h2>Shortcuts</h2><div class="grid">{shortcut_cards}</div></section>
            <section><h2>Recently visited</h2><div class="grid">{recent_cards}</div></section>
          </main></body>
        </html>
    """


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
        self.setMinimumWidth(520)
        self.setObjectName("proxySettingsDialog")
        self.proxy_profiles: list[ProxyProfile] = []
        self.loaded_proxy_file_path = ""
        self.proxy_file_reloaded = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)
        heading = QLabel("Connection")
        heading.setObjectName("settingsHeading")
        layout.addWidget(heading)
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
                "to select another proxy type. WireGuard can be used as a "
                "browser-only tunnel when wireproxy is installed."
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


class HistoryTab(QWidget):
    history_requested = Signal(str)
    clear_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 28)
        layout.setSpacing(14)

        header = QHBoxLayout()
        title = QLabel("History", self)
        title.setObjectName("historyTitle")
        header.addWidget(title)
        header.addStretch(1)
        clear_button = QPushButton("Clear history", self)
        clear_button.clicked.connect(self.clear_requested)
        header.addWidget(clear_button)
        layout.addLayout(header)

        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText("Search history")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.filter_entries)
        layout.addWidget(self.search_input)

        self.entries_list = QListWidget(self)
        self.entries_list.setObjectName("historyList")
        self.entries_list.itemActivated.connect(self.open_entry)
        layout.addWidget(self.entries_list)

    def set_entries(self, entries: list[dict[str, str]]) -> None:
        self.entries_list.clear()
        if not entries:
            empty_item = QListWidgetItem("No history yet")
            empty_item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.entries_list.addItem(empty_item)
            return

        for entry in entries:
            title = entry["title"] or entry["url"]
            item = QListWidgetItem(f"{title}\n{entry['url']}")
            item.setData(Qt.ItemDataRole.UserRole, entry["url"])
            item.setToolTip(entry["url"])
            self.entries_list.addItem(item)
        self.filter_entries(self.search_input.text())

    def filter_entries(self, text: str) -> None:
        query = text.strip().casefold()
        for index in range(self.entries_list.count()):
            item = self.entries_list.item(index)
            item.setHidden(bool(query and query not in item.text().casefold()))

    def open_entry(self, item: QListWidgetItem) -> None:
        url = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(url, str):
            self.history_requested.emit(url)


class LibrarySidebar(QWidget):
    url_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(10)

        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText("Filter bookmarks and history")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.filter_entries)
        layout.addWidget(self.search_input)

        self.tabs = QTabWidget(self)
        self.tabs.setObjectName("libraryTabs")
        self.bookmarks_list = QListWidget(self)
        self.bookmarks_list.setObjectName("libraryList")
        self.history_list = QListWidget(self)
        self.history_list.setObjectName("libraryList")
        self.tabs.addTab(self.bookmarks_list, "Bookmarks")
        self.tabs.addTab(self.history_list, "History")
        self.bookmarks_list.itemActivated.connect(self.open_entry)
        self.history_list.itemActivated.connect(self.open_entry)
        layout.addWidget(self.tabs)

    def set_entries(
        self,
        bookmarks: list[dict[str, str]],
        history: list[dict[str, str]],
    ) -> None:
        self._populate_list(self.bookmarks_list, bookmarks, "No bookmarks yet.")
        self._populate_list(self.history_list, history, "No history yet.")
        self.filter_entries(self.search_input.text())

    @staticmethod
    def _populate_list(
        target_list: QListWidget,
        entries: list[dict[str, str]],
        empty_message: str,
    ) -> None:
        target_list.clear()
        if not entries:
            empty_item = QListWidgetItem(empty_message)
            empty_item.setFlags(Qt.ItemFlag.NoItemFlags)
            target_list.addItem(empty_item)
            return
        for entry in entries:
            url = entry["url"]
            item = QListWidgetItem(f"{entry['title'] or url}\n{url}")
            item.setData(Qt.ItemDataRole.UserRole, url)
            item.setToolTip(url)
            target_list.addItem(item)

    def filter_entries(self, text: str) -> None:
        query = text.strip().casefold()
        for target_list in (self.bookmarks_list, self.history_list):
            for index in range(target_list.count()):
                item = target_list.item(index)
                item.setHidden(
                    item.data(Qt.ItemDataRole.UserRole) is not None
                    and bool(query and query not in item.text().casefold())
                )

    def open_entry(self, item: QListWidgetItem) -> None:
        url = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(url, str):
            self.url_requested.emit(url)


class UrlResearchTab(QWidget):
    research_requested = Signal(str)
    source_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        scroll_area = QScrollArea(self)
        scroll_area.setObjectName("researchScrollArea")
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        content = QWidget()
        scroll_area.setWidget(content)
        outer_layout.addWidget(scroll_area)

        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 32)
        layout.setSpacing(16)

        title = QLabel("Site research", content)
        title.setObjectName("researchTitle")
        layout.addWidget(title)
        description = QLabel(
            "Review passive DNS and registration data, then open public sources.",
            content,
        )
        description.setObjectName("researchDescription")
        layout.addWidget(description)

        search_row = QHBoxLayout()
        self.target_input = QLineEdit(content)
        self.target_input.setClearButtonEnabled(True)
        self.target_input.setPlaceholderText("Enter a domain or website URL")
        self.target_input.returnPressed.connect(self.submit_research)
        search_row.addWidget(self.target_input, 1)
        self.analyze_button = QPushButton("Analyze", content)
        self.analyze_button.setObjectName("researchPrimary")
        self.analyze_button.clicked.connect(self.submit_research)
        search_row.addWidget(self.analyze_button)
        layout.addLayout(search_row)

        privacy_note = QLabel(
            "Lookups run only when you click Analyze. DNS uses this device's "
            "resolver; RDAP uses the browser's proxy route. Public source links "
            "open as regular browser tabs.",
            content,
        )
        privacy_note.setObjectName("researchNote")
        privacy_note.setWordWrap(True)
        layout.addWidget(privacy_note)

        card = QFrame(content)
        card.setObjectName("researchCard")
        card_layout = QGridLayout(card)
        card_layout.setContentsMargins(20, 18, 20, 18)
        card_layout.setHorizontalSpacing(24)
        card_layout.setVerticalSpacing(14)
        self.result_values: dict[str, QLabel] = {}
        fields = (
            ("Host", "host"),
            ("DNS addresses", "addresses"),
            ("Registrar", "registrar"),
            ("Registration events", "events"),
            ("Name servers", "nameservers"),
            ("Registry status", "statuses"),
            ("RDAP lookup", "rdap"),
        )
        for row, (label, key) in enumerate(fields):
            field_label = QLabel(label, card)
            field_label.setObjectName("researchFieldLabel")
            value_label = QLabel("Analyze a website to view results.", card)
            value_label.setObjectName("researchFieldValue")
            value_label.setTextFormat(Qt.TextFormat.PlainText)
            value_label.setWordWrap(True)
            card_layout.addWidget(field_label, row, 0, Qt.AlignmentFlag.AlignTop)
            card_layout.addWidget(value_label, row, 1)
            self.result_values[key] = value_label
        layout.addWidget(card)

        self.status_label = QLabel("", content)
        self.status_label.setObjectName("researchStatus")
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        sources_title = QLabel("Open public sources", content)
        sources_title.setObjectName("researchSectionTitle")
        layout.addWidget(sources_title)
        self.source_urls: dict[str, str] = {}
        sources_row = QHBoxLayout()
        self.source_buttons: dict[str, QPushButton] = {}
        for name in ("VirusTotal", "crt.sh", "urlscan.io"):
            button = QPushButton(name, content)
            button.setToolTip(f"Open {name} in a new browser tab")
            button.clicked.connect(
                lambda checked=False, source=name: self.open_source(source)
            )
            sources_row.addWidget(button)
            self.source_buttons[name] = button
        sources_row.addStretch(1)
        self.sources_container = QWidget(content)
        self.sources_container.setLayout(sources_row)
        self.sources_container.hide()
        layout.addWidget(self.sources_container)
        layout.addStretch(1)

    def set_target(self, target: str) -> None:
        self.target_input.setText(target)
        self.target_input.setFocus(Qt.FocusReason.OtherFocusReason)
        self.target_input.selectAll()

    def submit_research(self) -> None:
        target = self.target_input.text().strip()
        if not target:
            self.show_error("Enter a domain or website URL.")
            return
        self.research_requested.emit(target)

    def begin_research(self) -> None:
        self.analyze_button.setEnabled(False)
        self.target_input.setEnabled(False)
        self.status_label.setStyleSheet("")
        self.status_label.setText("Looking up DNS and RDAP data...")
        self.source_urls.clear()
        self.sources_container.hide()
        for value in self.result_values.values():
            value.setText("Checking...")

    def show_error(self, message: str) -> None:
        self.analyze_button.setEnabled(True)
        self.target_input.setEnabled(True)
        self.status_label.setStyleSheet("color: #fca5a5;")
        self.status_label.setText(message)
        self.source_urls.clear()
        self.sources_container.hide()
        for value in self.result_values.values():
            value.setText("No data available.")

    def show_result(self, result: UrlResearchResult) -> None:
        self.analyze_button.setEnabled(True)
        self.target_input.setEnabled(True)
        self.status_label.setStyleSheet("")
        target = result.target
        host_value = (
            f"[{target.hostname}]"
            if ":" in target.hostname
            else target.hostname
        )
        if target.port is not None:
            host_value = f"{host_value}:{target.port}"
        self.result_values["host"].setText(f"{target.scheme}://{host_value}")
        addresses = "\n".join(result.addresses) or "No IP addresses returned."
        if result.dns_error:
            addresses = f"{addresses}\nDNS: {result.dns_error}"
        self.result_values["addresses"].setText(addresses)
        self.result_values["registrar"].setText(
            result.registrar or "Not provided by the registry."
        )
        events = "\n".join(
            f"{action}: {date}" for action, date in result.registration_events
        )
        self.result_values["events"].setText(
            events or "No registration dates returned."
        )
        self.result_values["nameservers"].setText(
            "\n".join(result.nameservers) or "No name servers returned."
        )
        self.result_values["statuses"].setText(
            "\n".join(result.statuses) or "No registry statuses returned."
        )
        self.result_values["rdap"].setText(
            result.rdap_error or "Registration response received."
        )
        self.status_label.setText(f"Research complete for {target.hostname}.")
        self.source_urls = public_source_urls(target)
        self.sources_container.setVisible(bool(self.source_urls))

    def open_source(self, name: str) -> None:
        url = self.source_urls.get(name)
        if url:
            self.source_requested.emit(url)


class _ResearchWorkerSignals(QObject):
    completed = Signal(object, int, object, str)


class _ResearchWorker(QRunnable):
    def __init__(
        self,
        request_id: int,
        target: str,
        proxy_url: str,
    ) -> None:
        super().__init__()
        self.request_id = request_id
        self.target = target
        self.proxy_url = proxy_url
        self.signals = _ResearchWorkerSignals()
        self.setAutoDelete(False)

    def run(self) -> None:
        try:
            result = research_url(self.target, self.proxy_url)
        except ResearchInputError as exc:
            self.signals.completed.emit(self, self.request_id, None, str(exc))
        else:
            self.signals.completed.emit(self, self.request_id, result, "")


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
        self.proxy_route_blocked = bool(proxy_list_path)
        self.settings = QSettings("PyBrowser", "PyBrowser")

        self.setWindowTitle("Py Browser")
        self.resize(1280, 820)
        self.setStyleSheet(
            """
            QMainWindow, QDialog {
                background: #0b1120;
                color: #e2e8f0;
                font-family: "Segoe UI";
                font-size: 10pt;
            }
            QDialog#proxySettingsDialog {
                background: #101827;
            }
            QLabel#settingsHeading {
                color: #f8fafc;
                font-size: 18pt;
                font-weight: 650;
                margin-bottom: 4px;
            }
            QMenuBar, QToolBar, QStatusBar, QDockWidget {
                background: #111827;
                color: #e2e8f0;
            }
            QMenuBar { border-bottom: 1px solid #263449; }
            QMenuBar::item {
                color: #cbd5e1;
                padding: 8px 12px;
                margin: 3px 2px;
                border-radius: 6px;
            }
            QMenuBar::item:selected, QMenu::item:selected {
                background: #263b5d;
                color: #f8fafc;
            }
            QMenu {
                background: #151f30;
                color: #e2e8f0;
                border: 1px solid #334155;
                padding: 5px;
            }
            QMenu::item { color: #e2e8f0; padding: 8px 28px 8px 14px; }
            QToolBar {
                border: 0;
                spacing: 6px;
                padding: 7px 10px;
            }
            QToolBar#navigationToolbar {
                min-height: 54px;
                border-bottom: 1px solid #263449;
            }
            QToolBar#bookmarksToolbar {
                min-height: 34px;
                border-bottom: 1px solid #263449;
            }
            QToolButton {
                color: #cbd5e1;
                background: transparent;
                padding: 7px 9px;
                border: 1px solid transparent;
                border-radius: 8px;
            }
            QToolButton:hover { background: #23314a; color: #f8fafc; }
            QToolButton:pressed { background: #1d4ed8; color: #ffffff; }
            QToolButton:disabled { color: #64748b; }
            QToolButton#newTabButton {
                background: #1b273a;
                border: 1px solid #334155;
                font-size: 14pt;
                font-weight: 600;
                min-width: 34px;
                max-width: 34px;
                min-height: 34px;
                max-height: 34px;
                padding: 0;
            }
            QToolButton#newTabButton:hover {
                background: #263b5d;
                border-color: #60a5fa;
            }
            QLineEdit, QComboBox, QPlainTextEdit {
                color: #e2e8f0;
                background: #0b1220;
                selection-color: #ffffff;
                selection-background-color: #2563eb;
                border: 1px solid #334155;
                border-radius: 9px;
                padding: 8px 11px;
            }
            QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {
                border: 1px solid #60a5fa;
            }
            QLineEdit#addressBar {
                min-height: 34px;
                background: #151f30;
                border: 1px solid #334155;
                border-radius: 11px;
                padding: 7px 12px;
                font-size: 11pt;
            }
            QLineEdit#addressBar:focus {
                background: #19253a;
                border: 1px solid #60a5fa;
            }
            QLineEdit:disabled { color: #64748b; background: #111827; }
            QComboBox QAbstractItemView {
                color: #e2e8f0;
                background: #151f30;
                selection-background-color: #263b5d;
                border: 1px solid #334155;
            }
            QLabel#historyTitle {
                color: #f8fafc;
                font-size: 18pt;
                font-weight: 600;
            }
            QLabel#researchTitle {
                color: #f8fafc;
                font-size: 22pt;
                font-weight: 650;
            }
            QLabel#researchDescription, QLabel#researchNote,
            QLabel#researchFieldLabel {
                color: #94a3b8;
            }
            QLabel#researchNote { font-size: 9pt; }
            QLabel#researchSectionTitle {
                color: #cbd5e1;
                font-size: 11pt;
                font-weight: 600;
            }
            QLabel#researchFieldLabel { font-weight: 600; }
            QLabel#researchFieldValue { color: #e2e8f0; }
            QLabel#researchStatus { color: #93c5fd; }
            QFrame#researchCard {
                background: #111827;
                border: 1px solid #263449;
                border-radius: 12px;
            }
            QPushButton#researchPrimary {
                color: #ffffff;
                background: #2563eb;
                border-color: #3b82f6;
                font-weight: 600;
            }
            QPushButton#researchPrimary:hover {
                background: #1d4ed8;
                border-color: #60a5fa;
            }
            QListWidget#historyList {
                background: #0b1220;
                border: 1px solid #263449;
                border-radius: 10px;
                padding: 6px;
            }
            QListWidget#historyList::item {
                color: #e2e8f0;
                padding: 12px;
                border-bottom: 1px solid #1f2937;
                border-radius: 6px;
            }
            QListWidget#historyList::item:hover { background: #172338; }
            QListWidget#historyList::item:selected {
                background: #263b5d;
                color: #ffffff;
            }
            QListWidget#libraryList {
                background: #0b1220;
                border: 0;
                padding: 2px;
            }
            QListWidget#libraryList::item {
                color: #cbd5e1;
                padding: 10px 8px;
                border-bottom: 1px solid #1f2937;
                border-radius: 6px;
            }
            QListWidget#libraryList::item:hover { background: #1b273a; }
            QListWidget#libraryList::item:selected {
                color: #ffffff;
                background: #263b5d;
            }
            QTabWidget#libraryTabs::pane { border: 0; }
            QTabWidget::pane {
                border: 1px solid #1f2937;
                background: #0b1120;
            }
            QTabBar { color: #94a3b8; background: #111827; }
            QTabBar::tab {
                color: #94a3b8;
                background: #111827;
                padding: 10px 16px;
                margin-right: 4px;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
            }
            QTabBar::tab:hover { color: #e2e8f0; background: #1b273a; }
            QTabBar::tab:selected {
                color: #f8fafc;
                background: #0b1120;
                border-bottom: 2px solid #60a5fa;
            }
            QTabBar::close-button {
                width: 14px;
                height: 14px;
                subcontrol-position: right;
                margin: 0 4px 0 8px;
                border-radius: 7px;
            }
            QTabBar::close-button:hover {
                background: #475569;
            }
            QLabel { color: #cbd5e1; }
            QLabel#proxyStatus {
                color: #94a3b8;
                background: #111827;
                border: 1px solid #263449;
                border-radius: 8px;
                padding: 4px 8px;
            }
            QPushButton {
                color: #e2e8f0;
                background: #1f2937;
                padding: 8px 14px;
                border: 1px solid #334155;
                border-radius: 8px;
            }
            QPushButton:hover { background: #29384f; border-color: #475569; }
            QPushButton:pressed { background: #1d4ed8; }
            QDockWidget::title {
                background: #111827;
                color: #cbd5e1;
                padding: 7px 10px;
            }
            QStatusBar { border-top: 1px solid #263449; }
            QProgressBar {
                color: #e2e8f0;
                background: #1f2937;
                border: 0;
                border-radius: 5px;
                text-align: center;
            }
            QProgressBar::chunk { background: #3b82f6; border-radius: 5px; }
            QScrollBar:vertical {
                width: 10px;
                background: #111827;
                margin: 0;
            }
            QScrollBar::handle:vertical {
                min-height: 24px;
                background: #475569;
                border-radius: 5px;
            }
            QScrollBar::handle:vertical:hover { background: #64748b; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0;
            }
            QToolTip {
                color: #f8fafc;
                background: #1f2937;
                border: 1px solid #475569;
                padding: 5px 8px;
            }
            """
        )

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
            self.toggle_wireguard,
            QStyle.StandardPixmap.SP_ComputerIcon,
        )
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
            lambda: self.add_tab("about:blank"),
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

    def toggle_wireguard(self) -> None:
        if self.wireguard_proxy is not None:
            self.disconnect_wireguard()
            return

        config_path = str(self.settings.value("wireguard_config_path", ""))
        if not os.path.isfile(config_path):
            config_path, _selected_filter = QFileDialog.getOpenFileName(
                self,
                "Select WireGuard config",
                os.path.dirname(config_path) or os.path.abspath("."),
                "WireGuard configs (*.conf);;All files (*)",
            )
        if not config_path:
            return

        executable_path = str(self.settings.value("wireproxy_path", ""))
        if not executable_path:
            executable_path = shutil.which("wireproxy") or ""
        if not executable_path or not os.path.isfile(executable_path):
            executable_path, _selected_filter = QFileDialog.getOpenFileName(
                self,
                "Locate wireproxy",
                os.path.dirname(config_path),
                "wireproxy executable (wireproxy.exe);;All files (*)",
            )
        if not executable_path:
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
            QMessageBox.warning(self, "Could not start WireGuard", str(exc))
            return

        self.wireguard_proxy = helper
        self.proxy_route_blocked = False
        self.settings.setValue("wireguard_config_path", config_path)
        self.settings.setValue("wireproxy_path", executable_path)
        self.wireguard_action.setText("Disconnect VPN")
        self.wireguard_monitor.start()
        self.status_label.setText(self.proxy_status_text())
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
            self.append_proxy_log(f"Could not stop WireGuard helper: {exc}")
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
            self.wireguard_action.setText("WireGuard")
            self.status_label.setText("Proxy route could not be restored")
            QMessageBox.warning(self, "Could not restore proxy", str(exc))
            return

        self.wireguard_action.setText("WireGuard")
        self.status_label.setText(self.proxy_status_text())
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
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#0b1120"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#e2e8f0"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#0b1220"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#111827"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#e2e8f0"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#1f2937"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#e2e8f0"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#3b82f6"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1f2937"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#f8fafc"))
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

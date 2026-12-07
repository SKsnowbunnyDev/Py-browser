import html
from urllib.parse import quote, urlsplit

from PySide6.QtCore import QObject, QRunnable, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtWebEngineCore import QWebEnginePage

from .url_research import (
    ResearchInputError,
    UrlResearchResult,
    public_source_urls,
    research_url,
)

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


def target_for_image_search(text: str) -> str:
    value = text.strip()
    if not value:
        return "https://duckduckgo.com/?ia=images&iax=images"
    return (
        "https://duckduckgo.com/"
        f"?q={quote(value)}&ia=images&iax=images"
    )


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
              .search-actions {{ display: flex; gap: 8px; }}
              .image-search {{ color: #e2e8f0; background: #334155; }}
              .image-search:hover {{ background: #475569; }}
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
              <div class="search-actions">
                <button type="submit" name="ia" value="web">Search</button>
                <button class="image-search" type="submit" name="ia" value="images"
                        aria-label="Search images">Images</button>
              </div>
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

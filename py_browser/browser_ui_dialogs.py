import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .proxy_list import ProxyProfile, load_proxy_list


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


class WireGuardDialog(QDialog):
    connect_requested = Signal(str, str)
    disconnect_requested = Signal()

    def __init__(
        self,
        config_path: str,
        executable_path: str,
        connected: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("WireGuard")
        self.setObjectName("wireGuardDialog")
        self.setMinimumWidth(560)
        self.connected = connected

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("WireGuard tunnel", self)
        title.setObjectName("settingsHeading")
        layout.addWidget(title)
        description = QLabel(
            "Route this browser through a WireGuard config using wireproxy. "
            "This does not change Windows or other apps' network routes.",
            self,
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        self.status_label = QLabel(self)
        self.status_label.setObjectName("wireGuardStatus")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        layout.addWidget(QLabel("WireGuard configuration", self))
        config_row = QHBoxLayout()
        self.config_input = QLineEdit(config_path, self)
        self.config_input.setPlaceholderText("Select a standard .conf file")
        config_row.addWidget(self.config_input, 1)
        config_browse = QPushButton("Browse…", self)
        config_browse.clicked.connect(self.browse_config)
        config_row.addWidget(config_browse)
        layout.addLayout(config_row)

        layout.addWidget(QLabel("wireproxy executable", self))
        executable_row = QHBoxLayout()
        self.executable_input = QLineEdit(executable_path, self)
        self.executable_input.setPlaceholderText("Select wireproxy.exe")
        executable_row.addWidget(self.executable_input, 1)
        executable_browse = QPushButton("Browse…", self)
        executable_browse.clicked.connect(self.browse_executable)
        executable_row.addWidget(executable_browse)
        layout.addLayout(executable_row)

        controls = QHBoxLayout()
        controls.addStretch(1)
        self.connect_button = QPushButton("Connect", self)
        self.connect_button.setObjectName("researchPrimary")
        self.connect_button.clicked.connect(self.request_connect)
        controls.addWidget(self.connect_button)
        self.disconnect_button = QPushButton("Disconnect", self)
        self.disconnect_button.clicked.connect(self.disconnect_requested)
        controls.addWidget(self.disconnect_button)
        close_button = QPushButton("Close", self)
        close_button.clicked.connect(self.reject)
        controls.addWidget(close_button)
        layout.addLayout(controls)

        self.config_input.textChanged.connect(self.update_controls)
        self.executable_input.textChanged.connect(self.update_controls)
        self.set_connection_state(
            connected,
            "Connected — browser traffic only."
            if connected
            else "Disconnected. Connect to route browser traffic through this tunnel.",
        )

    def browse_config(self) -> None:
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Select WireGuard config",
            self.config_input.text() or os.path.abspath("."),
            "WireGuard configs (*.conf);;All files (*)",
        )
        if path:
            self.config_input.setText(path)

    def browse_executable(self) -> None:
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Locate wireproxy",
            os.path.dirname(self.executable_input.text())
            or os.path.dirname(self.config_input.text())
            or os.path.abspath("."),
            "wireproxy executable (wireproxy.exe);;All files (*)",
        )
        if path:
            self.executable_input.setText(path)

    def request_connect(self) -> None:
        config_path = self.config_input.text().strip()
        executable_path = self.executable_input.text().strip()
        if not os.path.isfile(config_path):
            self.set_status("Select an existing WireGuard .conf file.", "error")
            return
        if not os.path.isfile(executable_path):
            self.set_status("Select an existing wireproxy executable.", "error")
            return
        self.set_status("Starting browser-only WireGuard tunnel…", "working")
        self.connect_requested.emit(config_path, executable_path)

    def update_controls(self) -> None:
        self.connect_button.setEnabled(
            not self.connected
            and bool(self.config_input.text().strip())
            and bool(self.executable_input.text().strip())
        )
        self.disconnect_button.setEnabled(self.connected)
        self.config_input.setEnabled(not self.connected)
        self.executable_input.setEnabled(not self.connected)

    def set_status(self, message: str, state: str = "info") -> None:
        colors = {
            "connected": "#86efac",
            "error": "#fca5a5",
            "info": "#94a3b8",
            "working": "#93c5fd",
        }
        color = colors.get(state, colors["info"])
        self.status_label.setText(message)
        self.status_label.setStyleSheet(f"color: {color};")

    def set_connection_state(self, connected: bool, message: str) -> None:
        self.connected = connected
        self.update_controls()
        self.set_status(message, "connected" if connected else "info")

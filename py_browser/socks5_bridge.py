import logging
import select
import socket
import socketserver
import threading
from urllib.parse import urlsplit

from .proxy_list import ProxyProfile

LOGGER = logging.getLogger(__name__)


def _receive_exact(connection: socket.socket, length: int) -> bytes:
    data = bytearray()
    while len(data) < length:
        chunk = connection.recv(length - len(data))
        if not chunk:
            raise EOFError("SOCKS5 connection closed during handshake.")
        data.extend(chunk)
    return bytes(data)


def _send_socks_failure(connection: socket.socket, code: int = 1) -> None:
    try:
        connection.sendall(bytes((5, code, 0, 1, 0, 0, 0, 0, 0, 0)))
    except OSError:
        pass


class _Socks5Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        client = self.request
        upstream = None
        try:
            if not isinstance(self.server, _ThreadedSocksServer):
                raise RuntimeError("Unexpected SOCKS5 bridge server type.")
            client.settimeout(self.server.timeout_seconds)
            destination = self._read_client_request(client)
            if destination is None:
                return

            profile = self.server.profile
            proxy = urlsplit(profile.proxy_url)
            if proxy.hostname is None or proxy.port is None:
                raise ValueError("The upstream SOCKS5 proxy URL is incomplete.")
            upstream = socket.create_connection(
                (proxy.hostname, proxy.port),
                timeout=self.server.timeout_seconds,
            )
            upstream.settimeout(self.server.timeout_seconds)

            if not self._authenticate_upstream(upstream, profile):
                _send_socks_failure(client, 2)
                return
            if not self._connect_upstream(upstream, destination):
                _send_socks_failure(client, 5)
                return

            client.sendall(bytes((5, 0, 0, 1, 0, 0, 0, 0, 0, 0)))
            client.settimeout(None)
            upstream.settimeout(None)
            self._relay(client, upstream)
        except (EOFError, OSError, UnicodeError, ValueError) as exc:
            if (
                isinstance(self.server, _ThreadedSocksServer)
                and self.server.log_failures
            ):
                LOGGER.warning("SOCKS5 credential relay failed: %s", exc)
            _send_socks_failure(client)
        finally:
            if upstream is not None:
                upstream.close()

    @staticmethod
    def _read_client_request(
        client: socket.socket,
    ) -> tuple[str, int] | None:
        version, method_count = _receive_exact(client, 2)
        methods = _receive_exact(client, method_count)
        if version != 5 or 0 not in methods:
            client.sendall(bytes((5, 255)))
            return None
        client.sendall(bytes((5, 0)))

        version, command, _reserved, address_type = _receive_exact(client, 4)
        if version != 5 or command != 1:
            _send_socks_failure(client, 7)
            return None
        if address_type == 1:
            host = socket.inet_ntop(socket.AF_INET, _receive_exact(client, 4))
        elif address_type == 4:
            host = socket.inet_ntop(socket.AF_INET6, _receive_exact(client, 16))
        elif address_type == 3:
            name_length = _receive_exact(client, 1)[0]
            host = _receive_exact(client, name_length).decode("ascii")
        else:
            _send_socks_failure(client, 8)
            return None
        port = int.from_bytes(_receive_exact(client, 2), "big")
        if not 1 <= port <= 65535:
            _send_socks_failure(client, 1)
            return None
        return host, port

    @staticmethod
    def _authenticate_upstream(
        upstream: socket.socket,
        profile: ProxyProfile,
    ) -> bool:
        methods = bytes((0, 2)) if profile.username is not None else bytes((0,))
        upstream.sendall(bytes((5, len(methods))) + methods)
        version, method = _receive_exact(upstream, 2)
        if version != 5:
            return False
        if method == 0:
            return True
        username_value = profile.username
        password_value = profile.password
        if method != 2 or username_value is None or password_value is None:
            return False

        username = username_value.encode("utf-8")
        password = password_value.encode("utf-8")
        if not 1 <= len(username) <= 255 or not 1 <= len(password) <= 255:
            raise ValueError("SOCKS5 username/password length is outside protocol limits.")
        upstream.sendall(
            bytes((1, len(username)))
            + username
            + bytes((len(password),))
            + password
        )
        auth_version, status = _receive_exact(upstream, 2)
        return auth_version == 1 and status == 0

    @staticmethod
    def _connect_upstream(
        upstream: socket.socket,
        destination: tuple[str, int],
    ) -> bool:
        host, port = destination
        try:
            address = socket.inet_pton(socket.AF_INET, host)
            address_type = 1
        except OSError:
            try:
                address = socket.inet_pton(socket.AF_INET6, host)
                address_type = 4
            except OSError:
                address = host.encode("idna")
                if not 1 <= len(address) <= 255:
                    raise ValueError("Destination hostname exceeds SOCKS5 limits.")
                address_type = 3

        if address_type == 3:
            request = bytes((5, 1, 0, 3, len(address))) + address
        else:
            request = bytes((5, 1, 0, address_type)) + address
        upstream.sendall(request + port.to_bytes(2, "big"))

        version, reply, _reserved, address_type = _receive_exact(upstream, 4)
        if address_type == 1:
            _receive_exact(upstream, 4)
        elif address_type == 4:
            _receive_exact(upstream, 16)
        elif address_type == 3:
            _receive_exact(upstream, _receive_exact(upstream, 1)[0])
        else:
            return False
        _receive_exact(upstream, 2)
        return version == 5 and reply == 0

    @staticmethod
    def _relay(client: socket.socket, upstream: socket.socket) -> None:
        while True:
            readable, _, exceptional = select.select(
                (client, upstream),
                (),
                (client, upstream),
                60,
            )
            if exceptional:
                return
            for source in readable:
                data = source.recv(65536)
                if not data:
                    return
                destination = upstream if source is client else client
                destination.sendall(data)


class _ThreadedSocksServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    block_on_close = False

    def __init__(
        self,
        profile: ProxyProfile,
        timeout_seconds: float,
        log_failures: bool,
    ) -> None:
        self.profile = profile
        self.timeout_seconds = timeout_seconds
        self.log_failures = log_failures
        proxy = urlsplit(profile.proxy_url)
        if proxy.hostname is None or proxy.port is None:
            raise ValueError("The upstream SOCKS5 proxy URL is incomplete.")
        super().__init__(("127.0.0.1", 0), _Socks5Handler)


class Socks5AuthBridge:
    def __init__(
        self,
        profile: ProxyProfile,
        timeout_seconds: float = 15,
        log_failures: bool = True,
    ) -> None:
        if not profile.proxy_url.startswith("socks5://"):
            raise ValueError("The SOCKS5 authentication bridge requires a SOCKS5 proxy.")
        if profile.username is None or profile.password is None:
            raise ValueError("The SOCKS5 authentication bridge requires credentials.")
        if not 1 <= len(profile.username.encode("utf-8")) <= 255:
            raise ValueError("SOCKS5 username length is outside protocol limits.")
        if not 1 <= len(profile.password.encode("utf-8")) <= 255:
            raise ValueError("SOCKS5 password length is outside protocol limits.")
        if timeout_seconds <= 0:
            raise ValueError("SOCKS5 bridge timeout must be greater than zero.")
        self.profile = profile
        self.server = _ThreadedSocksServer(
            profile,
            timeout_seconds,
            log_failures,
        )
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.1},
            name="Py Browser SOCKS5 bridge",
            daemon=True,
        )
        self.thread.start()

    @property
    def local_proxy_url(self) -> str:
        port = self.server.server_address[1]
        return f"socks5://127.0.0.1:{port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

import base64
import logging
import select
import socket
import socketserver
import ssl
import threading
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from .proxy import validate_proxy_url, validate_proxy_ip_override
from .proxy_list import ProxyProfile
from .socks5_bridge import Socks5AuthBridge

LOGGER = logging.getLogger(__name__)
_HEADER_END = b"\r\n\r\n"
_MAX_HEADER_SIZE = 65536


@dataclass(frozen=True)
class _Route:
    profile: ProxyProfile | None
    proxy_ip: str
    socks_bridge: Socks5AuthBridge | None
    timeout_seconds: float
    blocked: bool


def _receive_exact(connection: socket.socket, length: int) -> bytes:
    data = bytearray()
    while len(data) < length:
        chunk = connection.recv(length - len(data))
        if not chunk:
            raise EOFError("Proxy closed during the SOCKS5 handshake.")
        data.extend(chunk)
    return bytes(data)


def _read_headers(connection: socket.socket) -> tuple[bytes, bytes]:
    data = bytearray()
    while _HEADER_END not in data:
        chunk = connection.recv(4096)
        if not chunk:
            raise EOFError("Connection closed before HTTP headers were complete.")
        data.extend(chunk)
        if len(data) > _MAX_HEADER_SIZE:
            raise ValueError("HTTP headers exceed the supported size.")
    end = data.index(_HEADER_END) + len(_HEADER_END)
    return bytes(data[:end]), bytes(data[end:])


class _ClientDisconnected(Exception):
    pass


def _read_client_headers(client: socket.socket) -> tuple[bytes, bytes]:
    try:
        return _read_headers(client)
    except (EOFError, OSError) as exc:
        raise _ClientDisconnected(str(exc)) from exc


def _send_to_client(client: socket.socket, response: bytes) -> None:
    try:
        client.sendall(response)
    except OSError as exc:
        raise _ClientDisconnected(str(exc)) from exc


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
            try:
                data = source.recv(65536)
            except OSError as exc:
                if source is client:
                    raise _ClientDisconnected(str(exc)) from exc
                raise
            if not data:
                return
            destination = upstream if source is client else client
            try:
                destination.sendall(data)
            except OSError as exc:
                if destination is client:
                    raise _ClientDisconnected(str(exc)) from exc
                raise


def _proxy_authorization(profile: ProxyProfile) -> bytes | None:
    if profile.username is None or profile.password is None:
        return None
    raw = f"{profile.username}:{profile.password}".encode("utf-8")
    encoded = base64.b64encode(raw)
    return b"Proxy-Authorization: Basic " + encoded + b"\r\n"


def _headers_with_proxy_auth(
    header_block: bytes,
    authorization: bytes | None,
    *,
    request_target: str | None = None,
    close_connection: bool = False,
) -> bytes:
    lines = header_block[:-len(_HEADER_END)].split(b"\r\n")
    request_parts = lines[0].split(b" ", 2)
    if len(request_parts) != 3:
        raise ValueError("Invalid HTTP request line.")
    if request_target is not None:
        request_parts[1] = request_target.encode("ascii")
    output = [b" ".join(request_parts)]
    for line in lines[1:]:
        if b":" not in line:
            continue
        name = line.partition(b":")[0]
        lower_name = name.strip().lower()
        if lower_name in {b"proxy-authorization", b"proxy-connection"}:
            continue
        if close_connection and lower_name == b"connection":
            continue
        output.append(line)
    if authorization is not None:
        output.append(authorization.rstrip(b"\r\n"))
    if close_connection:
        output.append(b"Connection: close")
    return b"\r\n".join(output) + _HEADER_END


def _parse_connect_target(target: str) -> tuple[str, int]:
    parsed = urlsplit(f"//{target}")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Credentials are not allowed in CONNECT destinations.")
    if parsed.path or parsed.query or parsed.fragment:
        raise ValueError("Invalid CONNECT destination.")
    if not parsed.hostname or parsed.port is None or not 1 <= parsed.port <= 65535:
        raise ValueError("CONNECT destination must include a host and port.")
    return parsed.hostname, parsed.port


def _parse_http_target(
    target: str,
    header_block: bytes,
) -> tuple[str, int, str]:
    parsed = urlsplit(target)
    if parsed.scheme:
        if parsed.scheme.lower() != "http":
            raise ValueError("Only HTTP requests use absolute-form proxy URLs.")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("Credentials are not allowed in HTTP destinations.")
        host = parsed.hostname
        parsed_port = parsed.port
        port = 80 if parsed_port is None else parsed_port
        if not 1 <= port <= 65535:
            raise ValueError("HTTP destination port is outside the valid range.")
        origin_form = parsed.path or "/"
        if parsed.query:
            origin_form += "?" + parsed.query
    else:
        host = ""
        port = 80
        for line in header_block[:-len(_HEADER_END)].split(b"\r\n")[1:]:
            name, separator, value = line.partition(b":")
            if separator and name.strip().lower() == b"host":
                authority = urlsplit("//" + value.decode("iso-8859-1").strip())
                if authority.username is not None or authority.password is not None:
                    raise ValueError("Credentials are not allowed in HTTP destinations.")
                host = authority.hostname or ""
                parsed_port = authority.port
                port = 80 if parsed_port is None else parsed_port
                if not 1 <= port <= 65535:
                    raise ValueError("HTTP destination port is outside the valid range.")
                break
        origin_form = target or "/"
    if not host:
        raise ValueError("HTTP request must include a destination host.")
    return host, port, origin_form


def _open_direct_connection(
    host: str,
    port: int,
    timeout_seconds: float,
) -> socket.socket:
    connection = socket.create_connection(
        (host, port),
        timeout=timeout_seconds,
    )
    connection.settimeout(None)
    return connection


def _open_http_proxy_connection(route: _Route) -> socket.socket:
    profile = route.profile
    if profile is None:
        raise ValueError("No upstream HTTP proxy is configured.")
    parsed = urlsplit(profile.proxy_url)
    if parsed.hostname is None or parsed.port is None:
        raise ValueError("Upstream proxy URL is incomplete.")
    connect_host = route.proxy_ip or parsed.hostname
    connection = socket.create_connection(
        (connect_host, parsed.port),
        timeout=route.timeout_seconds,
    )
    if parsed.scheme.lower() == "https":
        try:
            connection = ssl.create_default_context().wrap_socket(
                connection,
                server_hostname=parsed.hostname,
            )
        except (OSError, ssl.SSLError):
            connection.close()
            raise
    connection.settimeout(route.timeout_seconds)
    return connection


def _socks_address(host: str) -> bytes:
    try:
        return bytes((1,)) + socket.inet_pton(socket.AF_INET, host)
    except OSError:
        try:
            return bytes((4,)) + socket.inet_pton(socket.AF_INET6, host)
        except OSError:
            domain = host.encode("idna")
            if not 1 <= len(domain) <= 255:
                raise ValueError("Destination hostname exceeds SOCKS5 limits.")
            return bytes((3, len(domain))) + domain


def _open_socks_connection(
    route: _Route,
    host: str,
    port: int,
) -> socket.socket:
    profile = route.profile
    if profile is None:
        return _open_direct_connection(host, port, route.timeout_seconds)
    proxy = urlsplit(
        route.socks_bridge.local_proxy_url
        if route.socks_bridge is not None
        else profile.proxy_url
    )
    if proxy.hostname is None or proxy.port is None:
        raise ValueError("Upstream SOCKS5 URL is incomplete.")
    connection = socket.create_connection(
        (proxy.hostname, proxy.port),
        timeout=route.timeout_seconds,
    )
    try:
        connection.sendall(bytes((5, 1, 0)))
        version, method = _receive_exact(connection, 2)
        if version != 5 or method != 0:
            raise OSError("SOCKS5 proxy rejected the no-auth client.")
        address = _socks_address(host)
        connection.sendall(
            bytes((5, 1, 0))
            + address
            + port.to_bytes(2, "big")
        )
        reply_data = _receive_exact(connection, 4)
        version, reply, address_type = reply_data[0], reply_data[1], reply_data[3]
        if address_type == 1:
            _receive_exact(connection, 4)
        elif address_type == 4:
            _receive_exact(connection, 16)
        elif address_type == 3:
            _receive_exact(connection, _receive_exact(connection, 1)[0])
        else:
            raise OSError("SOCKS5 proxy returned an invalid address type.")
        _receive_exact(connection, 2)
        if version != 5 or reply != 0:
            raise OSError(f"SOCKS5 proxy connection failed with code {reply}.")
        connection.settimeout(None)
        return connection
    except (EOFError, OSError, UnicodeError, ValueError):
        connection.close()
        raise


class _ProxyRequestHandler(socketserver.BaseRequestHandler):
    def setup(self) -> None:
        super().setup()
        if isinstance(self.server, _ProxyServer):
            self.server.register_client(self.request)

    def finish(self) -> None:
        if isinstance(self.server, _ProxyServer):
            self.server.unregister_client(self.request)
        super().finish()

    def handle(self) -> None:
        client = self.request
        client.settimeout(15)
        upstream = None
        destination_host = "unknown destination"
        try:
            header_block, extra = _read_client_headers(client)
            request_line = header_block.split(b"\r\n", 1)[0].decode("iso-8859-1")
            request_parts = request_line.split(" ", 2)
            if len(request_parts) != 3:
                raise ValueError("Invalid HTTP request line.")
            method, target = request_parts[:2]
            if not isinstance(self.server, _ProxyServer):
                raise RuntimeError("Unexpected local proxy server type.")
            route = self.server.current_route()
            if route.blocked:
                return

            scheme = (
                urlsplit(route.profile.proxy_url).scheme.lower()
                if route.profile is not None
                else ""
            )
            if method.upper() == "CONNECT":
                host, port = _parse_connect_target(target)
                destination_host = host
                if route.profile is None or scheme == "socks5":
                    upstream = _open_socks_connection(route, host, port)
                    self._respond(client, b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    if extra:
                        upstream.sendall(extra)
                    _relay(client, upstream)
                else:
                    self._handle_http_connect(client, route, host, port, extra)
                return

            host, port, origin_form = _parse_http_target(target, header_block)
            destination_host = host
            if route.profile is not None and scheme != "socks5":
                upstream = _open_http_proxy_connection(route)
                parsed_target = urlsplit(target)
                if parsed_target.scheme:
                    proxy_target = target
                else:
                    authority_host = f"[{host}]" if ":" in host else host
                    authority_port = f":{port}" if port != 80 else ""
                    proxy_target = (
                        f"http://{authority_host}{authority_port}{origin_form}"
                    )
                outgoing = _headers_with_proxy_auth(
                    header_block,
                    _proxy_authorization(route.profile),
                    request_target=proxy_target,
                )
                upstream.sendall(outgoing + extra)
            else:
                upstream = _open_socks_connection(route, host, port)
                outgoing = _headers_with_proxy_auth(
                    header_block,
                    None,
                    request_target=origin_form,
                    close_connection=True,
                )
                upstream.sendall(outgoing + extra)
            _relay(client, upstream)
        except _ClientDisconnected:
            pass
        except (EOFError, OSError, UnicodeError, ValueError) as exc:
            server = self.server
            server_is_closing = (
                isinstance(server, _ProxyServer)
                and server.is_client_closing(client)
            )
            server_logs_failures = (
                isinstance(server, _ProxyServer) and server.log_failures
            )
            if client.fileno() >= 0 and not server_is_closing and server_logs_failures:
                LOGGER.warning(
                    "Local proxy request to %s failed: %s",
                    destination_host,
                    exc,
                )
        finally:
            if upstream is not None:
                upstream.close()

    def _handle_http_connect(
        self,
        client: socket.socket,
        route: _Route,
        host: str,
        port: int,
        extra: bytes,
    ) -> None:
        upstream = _open_http_proxy_connection(route)
        try:
            profile = route.profile
            if profile is None:
                raise ValueError("No upstream HTTP proxy is configured.")
            host_header = f"[{host}]" if ":" in host else host
            authorization = _proxy_authorization(profile)
            request = (
                f"CONNECT {host_header}:{port} HTTP/1.1\r\n"
                f"Host: {host_header}:{port}\r\n"
            ).encode("ascii")
            if authorization is not None:
                request += authorization
            request += b"Proxy-Connection: Keep-Alive\r\n\r\n"
            upstream.sendall(request)
            response_headers, response_extra = _read_headers(upstream)
            status = response_headers.split(b"\r\n", 1)[0].split(b" ")
            connected = len(status) > 1 and status[1] == b"200"
            self._respond(client, response_headers + response_extra)
            if connected:
                if extra:
                    upstream.sendall(extra)
                _relay(client, upstream)
        finally:
            upstream.close()

    def _respond(self, client: socket.socket, response: bytes) -> None:
        _send_to_client(client, response)

class _ProxyServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    block_on_close = False

    def __init__(self, route: _Route, log_failures: bool) -> None:
        self._route = route
        self.log_failures = log_failures
        self._route_lock = threading.Lock()
        self._clients: set[socket.socket] = set()
        self._closing_clients: set[socket.socket] = set()
        self._clients_lock = threading.Lock()
        super().__init__(("127.0.0.1", 0), _ProxyRequestHandler)

    def current_route(self) -> _Route:
        with self._route_lock:
            return self._route

    def register_client(self, client: socket.socket) -> None:
        with self._clients_lock:
            self._clients.add(client)
            self._closing_clients.discard(client)

    def unregister_client(self, client: socket.socket) -> None:
        with self._clients_lock:
            self._clients.discard(client)
            self._closing_clients.discard(client)

    def is_client_closing(self, client: socket.socket) -> bool:
        with self._clients_lock:
            return client in self._closing_clients

    def set_route(self, route: _Route) -> _Route:
        with self._route_lock:
            previous = self._route
            self._route = route
        self.close_clients()
        return previous

    def close_clients(self) -> None:
        with self._clients_lock:
            clients = tuple(self._clients)
            self._closing_clients.update(clients)
        for client in clients:
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            client.close()


class ProxyRouter:
    def __init__(
        self,
        profile: ProxyProfile | None = None,
        proxy_ip: str = "",
        timeout_seconds: float = 15,
        blocked: bool = False,
        log_failures: bool = True,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("Proxy router timeout must be greater than zero.")
        self.timeout_seconds = timeout_seconds
        if blocked:
            if profile is not None or proxy_ip:
                raise ValueError("A blocked proxy router cannot have an upstream.")
            route = _Route(None, "", None, timeout_seconds, True)
        else:
            route = self._make_route(profile, proxy_ip, timeout_seconds, log_failures)
        try:
            self.server = _ProxyServer(route, log_failures)
        except OSError:
            if route.socks_bridge is not None:
                route.socks_bridge.close()
            raise
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.1},
            name="Py Browser proxy router",
            daemon=True,
        )
        try:
            self.thread.start()
        except RuntimeError:
            self.server.server_close()
            if route.socks_bridge is not None:
                route.socks_bridge.close()
            raise

    @property
    def local_proxy_url(self) -> str:
        port = self.server.server_address[1]
        return f"http://127.0.0.1:{port}"

    def _make_route(
        self,
        profile: ProxyProfile | None,
        proxy_ip: str,
        timeout_seconds: float,
        log_failures: bool,
    ) -> _Route:
        if profile is None:
            if proxy_ip:
                raise ValueError("A proxy IP override requires an HTTPS proxy.")
            return _Route(None, "", None, timeout_seconds, False)
        validate_proxy_url(profile.proxy_url)
        scheme = urlsplit(profile.proxy_url).scheme.lower()
        if scheme == "https":
            proxy_ip = validate_proxy_ip_override(profile.proxy_url, proxy_ip)
        else:
            if proxy_ip:
                validate_proxy_ip_override(profile.proxy_url, proxy_ip)
            proxy_ip = ""
        bridge = None
        if scheme == "socks5" and profile.username is not None:
            bridge = Socks5AuthBridge(profile, timeout_seconds, log_failures)
        return _Route(profile, proxy_ip, bridge, timeout_seconds, False)

    def set_proxy(self, profile: ProxyProfile | None, proxy_ip: str = "") -> None:
        route = self._make_route(
            profile,
            proxy_ip,
            self.timeout_seconds,
            self.server.log_failures,
        )
        previous = self.server.set_route(route)
        if previous.socks_bridge is not None:
            previous.socks_bridge.close()

    def set_blocked(self) -> None:
        route = _Route(None, "", None, self.timeout_seconds, True)
        previous = self.server.set_route(route)
        if previous.socks_bridge is not None:
            previous.socks_bridge.close()

    def close(self) -> None:
        self.server.close_clients()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        route = self.server.current_route()
        if route.socks_bridge is not None:
            route.socks_bridge.close()


def check_proxy(
    profile: ProxyProfile,
    proxy_ip: str = "",
    timeout_seconds: float = 3,
) -> bool:
    router = None
    connection = None
    try:
        router = ProxyRouter(
            profile,
            proxy_ip,
            timeout_seconds=timeout_seconds,
            log_failures=False,
        )
        local_proxy = urlsplit(router.local_proxy_url)
        if local_proxy.port is None:
            return False
        connection = socket.create_connection(
            ("127.0.0.1", local_proxy.port),
            timeout=timeout_seconds,
        )
        connection.settimeout(timeout_seconds)
        connection.sendall(
            b"CONNECT example.com:443 HTTP/1.1\r\n"
            b"Host: example.com:443\r\n\r\n"
        )
        connect_response, _extra = _read_headers(connection)
        connect_status = connect_response.split(b"\r\n", 1)[0].split()
        if len(connect_status) < 2 or connect_status[1] != b"200":
            return False

        connection = ssl.create_default_context().wrap_socket(
            connection,
            server_hostname="example.com",
        )
        connection.settimeout(timeout_seconds)
        connection.sendall(
            b"HEAD / HTTP/1.1\r\n"
            b"Host: example.com\r\n"
            b"Connection: close\r\n\r\n"
        )
        response_headers, _extra = _read_headers(connection)
        status = response_headers.split(b"\r\n", 1)[0].split()
        if len(status) < 2 or not status[1].isdigit():
            return False
        return 200 <= int(status[1]) < 500
    except (EOFError, OSError, UnicodeError, ValueError):
        return False
    finally:
        if connection is not None:
            connection.close()
        if router is not None:
            router.close()


def find_working_proxy(
    profiles: list[ProxyProfile],
    proxy_ip_overrides: list[str],
    cancel: threading.Event,
    on_progress: Callable[[int], None],
    start_index: int = 0,
    timeout_seconds: float = 1.5,
    on_check: Callable[[int, bool], None] | None = None,
) -> tuple[str, int | None]:
    if len(profiles) != len(proxy_ip_overrides):
        raise ValueError("Each proxy profile must have a matching IP override.")
    if not profiles:
        return "none", None
    start_index %= len(profiles)
    indices = list(range(start_index, len(profiles))) + list(range(start_index))
    for checked, index in enumerate(indices, start=1):
        profile = profiles[index]
        if cancel.is_set():
            return "cancelled", None
        working = check_proxy(
            profile,
            proxy_ip_overrides[index],
            timeout_seconds=timeout_seconds,
        )
        if on_check is not None:
            on_check(index, working)
        if working:
            return ("cancelled", None) if cancel.is_set() else ("found", index)
        on_progress(checked)
    return "none", None

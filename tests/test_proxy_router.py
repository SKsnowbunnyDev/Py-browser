import base64
import socket
import socketserver
import threading
import unittest
from unittest.mock import patch

from py_browser.proxy_list import ProxyProfile
from py_browser.proxy_router import (
    ProxyRouter,
    _ClientDisconnected,
    _read_client_headers,
    _relay,
    check_proxy,
    find_working_proxy,
)


def receive_exact(connection: socket.socket, length: int) -> bytes:
    data = bytearray()
    while len(data) < length:
        chunk = connection.recv(length - len(data))
        if not chunk:
            raise EOFError("connection closed")
        data.extend(chunk)
    return bytes(data)


def receive_headers(connection: socket.socket) -> bytes:
    data = bytearray()
    while b"\r\n\r\n" not in data:
        data.extend(connection.recv(4096))
    return bytes(data)


class MockHTTPProxy(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        response_body: bytes,
        tunnel_response: bool = False,
    ) -> None:
        self.response_body = response_body
        self.tunnel_response = tunnel_response
        self.request_headers: list[bytes] = []
        self.tunnel_request: bytes | None = None
        super().__init__(("127.0.0.1", 0), MockHTTPProxyHandler)


class MockHTTPProxyHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        if not isinstance(self.server, MockHTTPProxy):
            raise RuntimeError("Unexpected mock HTTP proxy type.")
        headers = receive_headers(self.request)
        self.server.request_headers.append(headers)
        if headers.startswith(b"CONNECT "):
            self.request.sendall(
                b"HTTP/1.1 200 Connection Established\r\n\r\n"
            )
            if self.server.tunnel_response:
                self.server.tunnel_request = receive_headers(self.request)
                self.request.sendall(
                    b"HTTP/1.1 200 OK\r\n"
                    b"Content-Length: 2\r\n"
                    b"Connection: close\r\n\r\nok"
                )
                return
            data = receive_exact(self.request, 5)
            self.request.sendall(data)
            return
        body = self.server.response_body
        self.request.sendall(
            b"HTTP/1.1 200 OK\r\n"
            + f"Content-Length: {len(body)}\r\n".encode("ascii")
            + b"Connection: close\r\n\r\n"
            + body
        )


class MockSocks5Proxy(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, credentials: tuple[str, str] | None = None) -> None:
        self.credentials = credentials
        self.destination: tuple[str, int] | None = None
        super().__init__(("127.0.0.1", 0), MockSocks5Handler)


class MockSocks5Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        if not isinstance(self.server, MockSocks5Proxy):
            raise RuntimeError("Unexpected mock SOCKS5 proxy type.")
        version, method_count = receive_exact(self.request, 2)
        if version != 5:
            raise AssertionError("Unexpected SOCKS5 protocol version.")
        methods = receive_exact(self.request, method_count)
        if self.server.credentials is None:
            if 0 not in methods:
                raise AssertionError("Client did not offer no-auth SOCKS5.")
            self.request.sendall(bytes((5, 0)))
        else:
            if 2 not in methods:
                raise AssertionError("Client did not offer SOCKS5 authentication.")
            self.request.sendall(bytes((5, 2)))
            auth_version, username_length = receive_exact(self.request, 2)
            username = receive_exact(self.request, username_length).decode()
            password_length = receive_exact(self.request, 1)[0]
            password = receive_exact(self.request, password_length).decode()
            if auth_version != 1:
                raise AssertionError("Unexpected SOCKS5 authentication version.")
            if (username, password) != self.server.credentials:
                self.request.sendall(bytes((1, 1)))
                return
            self.request.sendall(bytes((1, 0)))

        request = receive_exact(self.request, 4)
        if request != bytes((5, 1, 0, 3)):
            raise AssertionError("Unexpected SOCKS5 destination request.")
        host_length = receive_exact(self.request, 1)[0]
        host = receive_exact(self.request, host_length).decode()
        port = int.from_bytes(receive_exact(self.request, 2), "big")
        self.server.destination = (host, port)
        self.request.sendall(bytes((5, 0, 0, 1, 127, 0, 0, 1, 0, 1)))
        data = receive_exact(self.request, 5)
        self.request.sendall(data)


def start_server(server: socketserver.ThreadingTCPServer) -> threading.Thread:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread


class ProxyRouterTests(unittest.TestCase):
    def test_client_abort_while_sending_headers_is_a_disconnect(self) -> None:
        client, peer = socket.socketpair()
        client.close()
        try:
            with self.assertRaises(_ClientDisconnected):
                _read_client_headers(client)
        finally:
            peer.close()

    def test_client_abort_during_relay_is_a_disconnect(self) -> None:
        client, peer = socket.socketpair()
        upstream, upstream_peer = socket.socketpair()
        client.close()
        try:
            with patch(
                "py_browser.proxy_router.select.select",
                return_value=([client], [], []),
            ):
                with self.assertRaises(_ClientDisconnected):
                    _relay(client, upstream)
        finally:
            peer.close()
            upstream.close()
            upstream_peer.close()

    def test_blocked_router_does_not_fall_back_to_direct(self) -> None:
        router = ProxyRouter(blocked=True)
        port = int(router.local_proxy_url.rsplit(":", 1)[1])
        client = socket.create_connection(("127.0.0.1", port), timeout=3)
        client.settimeout(3)

        try:
            client.sendall(
                b"GET http://example.com/ HTTP/1.1\r\n"
                b"Host: example.com\r\n\r\n"
            )
            self.assertEqual(client.recv(1), b"")
        finally:
            client.close()
            router.close()

    def test_proxy_failure_log_includes_destination_host(self) -> None:
        profile = ProxyProfile("socks5://127.0.0.1:1080", None, None, 0)
        router = ProxyRouter(profile)
        port = int(router.local_proxy_url.rsplit(":", 1)[1])
        client = socket.create_connection(("127.0.0.1", port), timeout=3)
        client.settimeout(3)

        try:
            with self.assertLogs("py_browser.proxy_router", level="WARNING") as logs:
                with patch(
                    "py_browser.proxy_router._open_socks_connection",
                    side_effect=OSError("test connection failure"),
                ):
                    client.sendall(
                        b"CONNECT media.sndcdn.com:443 HTTP/1.1\r\n"
                        b"Host: media.sndcdn.com:443\r\n\r\n"
                    )
                    self.assertEqual(client.recv(1), b"")
            self.assertIn("media.sndcdn.com", logs.output[0])
        finally:
            client.close()
            router.close()

    def test_selects_first_working_profile_in_list_order(self) -> None:
        profiles = [
            ProxyProfile(f"http://proxy{index}.example:8080", None, None, index + 1)
            for index in range(3)
        ]
        progress: list[int] = []
        checks: list[tuple[int, bool]] = []
        with patch(
            "py_browser.proxy_router.check_proxy",
            side_effect=(False, True),
        ) as probe:
            result = find_working_proxy(
                profiles,
                ["", "", ""],
                threading.Event(),
                progress.append,
                timeout_seconds=1,
                on_check=lambda index, working: checks.append((index, working)),
            )

        self.assertEqual(result, ("found", 1))
        self.assertEqual(progress, [1])
        self.assertEqual(checks, [(0, False), (1, True)])
        self.assertEqual(probe.call_count, 2)

    def test_scan_wraps_from_selected_index(self) -> None:
        profiles = [
            ProxyProfile(f"http://proxy{index}.example:8080", None, None, index + 1)
            for index in range(3)
        ]
        progress: list[int] = []
        with patch(
            "py_browser.proxy_router.check_proxy",
            side_effect=(False, True),
        ) as probe:
            result = find_working_proxy(
                profiles,
                ["", "", ""],
                threading.Event(),
                progress.append,
                start_index=2,
            )

        self.assertEqual(result, ("found", 0))
        self.assertEqual(progress, [1])
        self.assertEqual(probe.call_args_list[0].args[0], profiles[2])
        self.assertEqual(probe.call_args_list[1].args[0], profiles[0])

    def test_scans_every_profile_when_all_fail(self) -> None:
        profiles = [
            ProxyProfile(f"http://proxy{index}.example:8080", None, None, index + 1)
            for index in range(3)
        ]
        progress: list[int] = []
        with patch(
            "py_browser.proxy_router.check_proxy",
            return_value=False,
        ) as probe:
            result = find_working_proxy(
                profiles,
                ["", "", ""],
                threading.Event(),
                progress.append,
            )

        self.assertEqual(result, ("none", None))
        self.assertEqual(progress, [1, 2, 3])
        self.assertEqual(probe.call_count, len(profiles))

    def test_health_check_requests_https_tunnel(self) -> None:
        upstream = MockHTTPProxy(b"", tunnel_response=True)
        upstream_thread = start_server(upstream)
        profile = ProxyProfile(
            f"http://127.0.0.1:{upstream.server_address[1]}",
            "health-user",
            "health-pass",
            1,
        )

        class PlaintextTestContext:
            def wrap_socket(
                self,
                connection: socket.socket,
                server_hostname: str,
            ) -> socket.socket:
                if server_hostname != "example.com":
                    raise AssertionError("Unexpected health-check hostname.")
                return connection

        try:
            with patch(
                "py_browser.proxy_router.ssl.create_default_context",
                return_value=PlaintextTestContext(),
            ):
                self.assertTrue(check_proxy(profile, timeout_seconds=1))
            self.assertIsNotNone(upstream.tunnel_request)
            self.assertTrue(upstream.tunnel_request.startswith(b"HEAD / HTTP/1.1"))
        finally:
            upstream.shutdown()
            upstream.server_close()
            upstream_thread.join(timeout=2)

    def test_routes_direct_http_requests_to_the_origin(self) -> None:
        origin = MockHTTPProxy(b"direct")
        origin_thread = start_server(origin)
        router = ProxyRouter()
        local_url = router.local_proxy_url
        origin_port = origin.server_address[1]

        try:
            response = self.fetch_through_router(
                local_url,
                f"http://127.0.0.1:{origin_port}/path",
            )
            self.assertEqual(response, b"direct")
            self.assertTrue(origin.request_headers[0].startswith(b"GET /path HTTP/1.1"))
            self.assertIn(b"Connection: close", origin.request_headers[0])
        finally:
            router.close()
            origin.shutdown()
            origin.server_close()
            origin_thread.join(timeout=2)

    def test_switches_http_upstream_without_changing_local_listener(self) -> None:
        first = MockHTTPProxy(b"first")
        second = MockHTTPProxy(b"second")
        first_thread = start_server(first)
        second_thread = start_server(second)
        first_profile = ProxyProfile(
            f"http://127.0.0.1:{first.server_address[1]}",
            "first-user",
            "first-pass",
            1,
        )
        second_profile = ProxyProfile(
            f"http://127.0.0.1:{second.server_address[1]}",
            "second-user",
            "second-pass",
            2,
        )
        router = ProxyRouter(first_profile)
        local_url = router.local_proxy_url

        try:
            self.assertEqual(self.fetch_through_router(local_url), b"first")
            router.set_proxy(second_profile)
            self.assertEqual(router.local_proxy_url, local_url)
            self.assertEqual(self.fetch_through_router(local_url), b"second")

            first_auth = base64.b64encode(b"first-user:first-pass")
            second_auth = base64.b64encode(b"second-user:second-pass")
            self.assertIn(b"Proxy-Authorization: Basic " + first_auth, first.request_headers[0])
            self.assertIn(b"Proxy-Authorization: Basic " + second_auth, second.request_headers[0])
        finally:
            router.close()
            first.shutdown()
            first.server_close()
            second.shutdown()
            second.server_close()
            first_thread.join(timeout=2)
            second_thread.join(timeout=2)

    def test_tunnels_https_through_http_proxy_with_authentication(self) -> None:
        upstream = MockHTTPProxy(b"")
        upstream_thread = start_server(upstream)
        profile = ProxyProfile(
            f"http://127.0.0.1:{upstream.server_address[1]}",
            "tunnel-user",
            "tunnel-pass",
            1,
        )
        router = ProxyRouter(profile)
        port = int(router.local_proxy_url.rsplit(":", 1)[1])
        client = socket.create_connection(("127.0.0.1", port), timeout=3)
        client.settimeout(3)

        try:
            client.sendall(
                b"CONNECT example.test:443 HTTP/1.1\r\n"
                b"Host: example.test:443\r\n\r\n"
            )
            response = receive_headers(client)
            self.assertIn(b"200 Connection Established", response)
            client.sendall(b"hello")
            self.assertEqual(receive_exact(client, 5), b"hello")
            authorization = base64.b64encode(b"tunnel-user:tunnel-pass")
            self.assertIn(
                b"Proxy-Authorization: Basic " + authorization,
                upstream.request_headers[0],
            )
        finally:
            client.close()
            router.close()
            upstream.shutdown()
            upstream.server_close()
            upstream_thread.join(timeout=2)

    def test_routes_authenticated_socks5_connect_tunnel(self) -> None:
        socks = MockSocks5Proxy(("router-user", "router-pass"))
        socks_thread = start_server(socks)
        profile = ProxyProfile(
            f"socks5://127.0.0.1:{socks.server_address[1]}",
            "router-user",
            "router-pass",
            1,
        )
        router = ProxyRouter(profile)
        local = router.local_proxy_url
        parsed_port = int(local.rsplit(":", 1)[1])
        client = socket.create_connection(("127.0.0.1", parsed_port), timeout=3)
        client.settimeout(3)

        try:
            client.sendall(
                b"CONNECT example.test:443 HTTP/1.1\r\n"
                b"Host: example.test:443\r\n\r\n"
            )
            response = receive_headers(client)
            self.assertIn(b"200 Connection Established", response)
            client.sendall(b"hello")
            self.assertEqual(receive_exact(client, 5), b"hello")
            self.assertEqual(socks.destination, ("example.test", 443))
        finally:
            client.close()
            router.close()
            socks.shutdown()
            socks.server_close()
            socks_thread.join(timeout=2)

    @staticmethod
    def fetch_through_router(
        local_url: str,
        target: str = "http://example.test/path",
    ) -> bytes:
        port = int(local_url.rsplit(":", 1)[1])
        client = socket.create_connection(("127.0.0.1", port), timeout=3)
        client.settimeout(3)
        client.sendall(
            f"GET {target} HTTP/1.1\r\n".encode("ascii")
            + b"Host: example.test\r\n"
            b"Connection: close\r\n\r\n"
        )
        response = bytearray()
        while True:
            chunk = client.recv(4096)
            if not chunk:
                break
            response.extend(chunk)
        client.close()
        return bytes(response).split(b"\r\n\r\n", 1)[1]


if __name__ == "__main__":
    unittest.main()

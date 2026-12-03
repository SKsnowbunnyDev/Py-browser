import socket
import socketserver
import threading
import unittest

from py_browser.proxy_list import ProxyProfile
from py_browser.socks5_bridge import Socks5AuthBridge


def receive_exact(connection: socket.socket, length: int) -> bytes:
    data = bytearray()
    while len(data) < length:
        chunk = connection.recv(length - len(data))
        if not chunk:
            raise EOFError("connection closed")
        data.extend(chunk)
    return bytes(data)


class MockSocks5Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    credentials: tuple[str, str] | None = None
    destination: tuple[str, int] | None = None


class MockSocks5Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        if not isinstance(self.server, MockSocks5Server):
            raise RuntimeError("Unexpected mock SOCKS5 server type.")
        version, method_count = receive_exact(self.request, 2)
        methods = receive_exact(self.request, method_count)
        self.request.sendall(bytes((5, 2 if 2 in methods else 0)))

        if 2 in methods:
            version, username_size = receive_exact(self.request, 2)
            username = receive_exact(self.request, username_size).decode()
            password_size = receive_exact(self.request, 1)[0]
            password = receive_exact(self.request, password_size).decode()
            self.server.credentials = (username, password)
            self.request.sendall(bytes((1, 0)))

        version, command, _reserved, address_type = receive_exact(self.request, 4)
        if address_type == 3:
            host_size = receive_exact(self.request, 1)[0]
            host = receive_exact(self.request, host_size).decode()
        else:
            raise AssertionError(f"Unexpected address type: {address_type}")
        port = int.from_bytes(receive_exact(self.request, 2), "big")
        self.server.destination = (host, port)
        self.request.sendall(bytes((5, 0, 0, 1, 127, 0, 0, 1, 0, 1)))
        data = receive_exact(self.request, 5)
        self.request.sendall(data)

class Socks5AuthBridgeTests(unittest.TestCase):
    def test_authenticates_upstream_and_relays_connect_traffic(self) -> None:
        server = MockSocks5Server(("127.0.0.1", 0), MockSocks5Handler)
        server.credentials = None
        server.destination = None
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        upstream_port = server.server_address[1]
        profile = ProxyProfile(
            proxy_url=f"socks5://127.0.0.1:{upstream_port}",
            username="proxy-user",
            password="p@ssword",
            line_number=1,
        )
        bridge = Socks5AuthBridge(profile)
        client = socket.create_connection(
            ("127.0.0.1", int(bridge.local_proxy_url.rsplit(":", 1)[1])),
            timeout=3,
        )
        client.settimeout(3)

        try:
            client.sendall(bytes((5, 1, 0)))
            self.assertEqual(receive_exact(client, 2), bytes((5, 0)))
            client.sendall(
                bytes((5, 1, 0, 3, len(b"example.test")))
                + b"example.test"
                + (80).to_bytes(2, "big")
            )
            self.assertEqual(receive_exact(client, 10)[1], 0)
            client.sendall(b"hello")
            self.assertEqual(receive_exact(client, 5), b"hello")
            self.assertEqual(server.credentials, ("proxy-user", "p@ssword"))
            self.assertEqual(server.destination, ("example.test", 80))
        finally:
            client.close()
            bridge.close()
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()

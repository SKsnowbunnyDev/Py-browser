import unittest

from py_browser.wireguard_proxy import _render_wireproxy_config


class WireGuardProxyConfigTests(unittest.TestCase):
    def test_adds_local_listener_without_changing_wireguard_settings(self) -> None:
        config = (
            "[Interface]\n"
            "PrivateKey = test-key\n"
            "Address = 10.0.0.2/32\n"
            "\n"
            "[Peer]\n"
            "PublicKey = peer-key\n"
            "AllowedIPs = 0.0.0.0/0\n"
            "Endpoint = vpn.example:51820\n"
        )

        generated = _render_wireproxy_config(config, 12345)

        self.assertIn("PrivateKey = test-key", generated)
        self.assertIn("AllowedIPs = 0.0.0.0/0", generated)
        self.assertTrue(
            generated.endswith(
                "[Socks5]\nBindAddress = 127.0.0.1:12345\n"
            )
        )
        self.assertNotIn("[Socks5]", config)

    def test_rejects_config_with_existing_socks5_section(self) -> None:
        config = "[Interface]\n[Peer]\n[Socks5]\nBindAddress = 127.0.0.1:1080\n"

        with self.assertRaisesRegex(ValueError, "already has a"):
            _render_wireproxy_config(config, 12345)

    def test_requires_wireguard_interface_and_peer_sections(self) -> None:
        with self.assertRaisesRegex(ValueError, "missing an \\[Interface\\]"):
            _render_wireproxy_config("[Peer]\n", 12345)


if __name__ == "__main__":
    unittest.main()

import unittest

from proxy import build_proxy_host_resolver_rule, validate_proxy_url


class ValidateProxyUrlTests(unittest.TestCase):
    def test_accepts_local_socks_endpoint(self) -> None:
        self.assertEqual(
            validate_proxy_url("socks5://127.0.0.1:25344"),
            "socks5://127.0.0.1:25344",
        )

    def test_accepts_http_proxy(self) -> None:
        self.assertEqual(
            validate_proxy_url("http://proxy.example:8080"),
            "http://proxy.example:8080",
        )

    def test_rejects_missing_port_and_unsupported_scheme(self) -> None:
        for value in ("socks5://127.0.0.1", "ftp://proxy.example:21"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_proxy_url(value)

    def test_rejects_credentials_in_proxy_url(self) -> None:
        with self.assertRaisesRegex(ValueError, "authentication"):
            validate_proxy_url("socks5://user:password@127.0.0.1:25344")

    def test_rejects_paths_and_surrounding_whitespace(self) -> None:
        for value in ("http://proxy.example:8080/path", " http://proxy.example:8080"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_proxy_url(value)

    def test_builds_browser_only_mapping_for_https_proxy(self) -> None:
        self.assertEqual(
            build_proxy_host_resolver_rule(
                "https://proxy.example:9002",
                "138.199.35.214",
            ),
            '--host-resolver-rules="MAP proxy.example 138.199.35.214"',
        )

    def test_rejects_override_without_https_hostname(self) -> None:
        for proxy_url in (
            "http://proxy.example:8080",
            "https://138.199.35.214:9002",
        ):
            with self.subTest(proxy_url=proxy_url), self.assertRaises(ValueError):
                build_proxy_host_resolver_rule(proxy_url, "138.199.35.214")


if __name__ == "__main__":
    unittest.main()

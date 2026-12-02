import unittest

from py_browser.proxy_list import parse_proxy_list


class ParseProxyListTests(unittest.TestCase):
    def test_reads_multiple_proxy_types_and_encoded_credentials(self) -> None:
        profiles = parse_proxy_list(
            "\n".join(
                [
                    "# My proxy list",
                    "http://alice:p%40ss%3Aword@proxy.example:8080",
                    "https://secure.example:8443",
                    "socks5://bob:secret@127.0.0.1:1080",
                ]
            )
        )

        self.assertEqual(len(profiles), 3)
        self.assertEqual(profiles[0].proxy_url, "http://proxy.example:8080")
        self.assertEqual(profiles[0].username, "alice")
        self.assertEqual(profiles[0].password, "p@ss:word")
        self.assertNotIn("alice", profiles[0].label)
        self.assertNotIn("p@ss", profiles[0].label)
        self.assertEqual(profiles[1].username, None)
        self.assertEqual(profiles[2].proxy_url, "socks5://127.0.0.1:1080")

    def test_rejects_partial_credentials_without_exposing_line_contents(self) -> None:
        with self.assertRaisesRegex(ValueError, "Line 1") as error:
            parse_proxy_list("http://private-user@proxy.example:8080")

        self.assertNotIn("private-user", str(error.exception))

    def test_rejects_invalid_proxy_schemes_and_percent_encoding(self) -> None:
        for value in (
            "ftp://proxy.example:21",
            "http://user:bad%XZ@proxy.example:8080",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_proxy_list(value)

    def test_skips_blank_and_comment_lines(self) -> None:
        profiles = parse_proxy_list(
            "\n# comment\n\nsocks5://proxy.example:1080\n"
        )
        self.assertEqual(len(profiles), 1)
        self.assertEqual(profiles[0].line_number, 4)

    def test_reads_host_port_username_password_format_as_http(self) -> None:
        profiles = parse_proxy_list(
            "45.38.107.97:6014:proxy-user:pass:with-colon"
        )

        self.assertEqual(profiles[0].proxy_url, "http://45.38.107.97:6014")
        self.assertEqual(profiles[0].username, "proxy-user")
        self.assertEqual(profiles[0].password, "pass:with-colon")
        self.assertNotIn("proxy-user", profiles[0].label)

    def test_supports_scheme_prefixed_legacy_credential_format(self) -> None:
        profiles = parse_proxy_list(
            "socks5://proxy.example:1080:proxy-user:proxy-pass"
        )

        self.assertEqual(profiles[0].proxy_url, "socks5://proxy.example:1080")
        self.assertEqual(profiles[0].username, "proxy-user")
        self.assertEqual(profiles[0].password, "proxy-pass")


if __name__ == "__main__":
    unittest.main()

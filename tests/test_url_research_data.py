import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from py_browser.url_research import (
    ResearchInputError,
    _rdap_summary,
    parse_research_target,
    public_source_urls,
    research_url,
)


class ParseResearchTargetTests(unittest.TestCase):
    def test_normalizes_hostname_and_keeps_web_scheme_and_port(self) -> None:
        target = parse_research_target("HTTP://Example.COM:8080/path")

        self.assertEqual(target.hostname, "example.com")
        self.assertEqual(target.scheme, "http")
        self.assertEqual(target.port, 8080)
        self.assertEqual(
            target.rdap_url,
            "https://rdap.org/domain/example.com",
        )

    def test_converts_internationalized_domain_to_idna(self) -> None:
        target = parse_research_target("bücher.example")

        self.assertEqual(target.hostname, "xn--bcher-kva.example")

    def test_rejects_non_web_schemes_and_embedded_credentials(self) -> None:
        for value in ("ftp://example.com", "https://user:pass@example.com"):
            with self.subTest(value=value), self.assertRaises(ResearchInputError):
                parse_research_target(value)

    def test_rejects_invalid_ports(self) -> None:
        for value in ("example.com:0", "example.com:65536"):
            with self.subTest(value=value), self.assertRaises(ResearchInputError):
                parse_research_target(value)

    def test_local_and_non_public_addresses_do_not_get_public_rdap_urls(self) -> None:
        for value in ("localhost", "127.0.0.1", "192.168.1.1"):
            with self.subTest(value=value):
                self.assertIsNone(parse_research_target(value).rdap_url)


class UrlResearchTests(unittest.TestCase):
    def test_collects_dns_and_registry_summary_without_network(self) -> None:
        rdap = {
            "entities": [
                {
                    "roles": ["registrar"],
                    "vcardArray": [
                        "vcard",
                        [["fn", {}, "text", "Example Registrar"]],
                    ],
                }
            ],
            "events": [
                {
                    "eventAction": "registration",
                    "eventDate": "2020-01-02T00:00:00Z",
                }
            ],
            "nameservers": [{"ldhName": "NS1.EXAMPLE.COM"}],
            "status": ["active"],
        }
        with (
            patch(
                "py_browser.url_research._resolve_addresses",
                return_value=("203.0.113.5",),
            ),
            patch(
                "py_browser.url_research._fetch_rdap",
                return_value=rdap,
            ) as fetch_rdap,
        ):
            result = research_url(
                "example.com",
                "http://127.0.0.1:8080",
            )

        self.assertEqual(result.addresses, ("203.0.113.5",))
        self.assertEqual(result.registrar, "Example Registrar")
        self.assertEqual(
            result.registration_events,
            (("Registration", "2020-01-02T00:00:00Z"),),
        )
        self.assertEqual(result.nameservers, ("ns1.example.com",))
        self.assertEqual(result.statuses, ("active",))
        fetch_rdap.assert_called_once_with(
            "https://rdap.org/domain/example.com",
            "http://127.0.0.1:8080",
            6.0,
        )

    def test_non_public_ip_skips_rdap(self) -> None:
        with patch("py_browser.url_research._fetch_rdap") as fetch_rdap:
            result = research_url("127.0.0.1", "http://127.0.0.1:8080")

        self.assertEqual(result.addresses, ("127.0.0.1",))
        self.assertIn("not available", result.rdap_error or "")
        fetch_rdap.assert_not_called()

    def test_dns_and_rdap_failures_are_reported(self) -> None:
        rdap_error = HTTPError(
            "https://rdap.org/domain/example.com",
            404,
            "Not Found",
            None,
            None,
        )
        with (
            patch(
                "py_browser.url_research._resolve_addresses",
                side_effect=OSError("DNS failed"),
            ),
            patch(
                "py_browser.url_research._fetch_rdap",
                side_effect=rdap_error,
            ),
        ):
            result = research_url("example.com", "http://127.0.0.1:8080")

        self.assertEqual(result.dns_error, "DNS failed")
        self.assertEqual(result.rdap_error, "RDAP server returned HTTP 404.")

    def test_public_sources_use_canonical_host(self) -> None:
        target = parse_research_target("https://Example.com/path")

        self.assertEqual(
            public_source_urls(target),
            {
                "VirusTotal": "https://www.virustotal.com/gui/domain/example.com",
                "crt.sh": "https://crt.sh/?q=example.com",
                "urlscan.io": "https://urlscan.io/search/#domain:example.com",
            },
        )


class RdapSummaryTests(unittest.TestCase):
    def test_ignores_malformed_optional_fields(self) -> None:
        self.assertEqual(
            _rdap_summary({"entities": "invalid", "events": [None], "status": 3}),
            (None, (), (), ()),
        )


if __name__ == "__main__":
    unittest.main()

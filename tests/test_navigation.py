import unittest

from py_browser.browser_ui import (
    START_PAGE_URL,
    connection_error_html,
    start_page_html,
    target_for_image_search,
    target_for_input,
)


class TargetForInputTests(unittest.TestCase):
    def test_empty_input_opens_home_page(self) -> None:
        self.assertEqual(target_for_input("  "), START_PAGE_URL)

    def test_search_terms_are_encoded(self) -> None:
        self.assertEqual(
            target_for_input("cats and dogs"),
            "https://duckduckgo.com/?q=cats%20and%20dogs",
        )

    def test_web_address_gets_https(self) -> None:
        self.assertEqual(target_for_input("example.com"), "https://example.com")

    def test_explicit_scheme_is_preserved(self) -> None:
        self.assertEqual(target_for_input("http://example.com"), "http://example.com")

    def test_image_search_terms_are_encoded(self) -> None:
        self.assertEqual(
            target_for_image_search("cats and dogs"),
            "https://duckduckgo.com/?q=cats%20and%20dogs&ia=images&iax=images",
        )

    def test_empty_image_search_opens_image_search(self) -> None:
        self.assertEqual(
            target_for_image_search(" "),
            "https://duckduckgo.com/?ia=images&iax=images",
        )

    def test_start_page_escapes_titles_and_omits_non_web_shortcuts(self) -> None:
        page = start_page_html(
            [
                {
                    "title": "<script>alert(1)</script>",
                    "url": "https://example.com/?a=1&b=2",
                },
                {"title": "Unsafe", "url": "javascript:alert(1)"},
            ],
            [],
        )

        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertIn("https://example.com/?a=1&amp;b=2", page)
        self.assertNotIn("javascript:", page)

    def test_start_page_includes_image_search_option(self) -> None:
        page = start_page_html([], [])
        self.assertIn('aria-label="Search images"', page)
        self.assertIn('name="ia" value="images"', page)

    def test_proxy_error_page_explains_proxy_and_escapes_url(self) -> None:
        page = connection_error_html("https://example.com/?q=<bad>", True)
        self.assertIn("configured proxy could not be reached", page)
        self.assertIn("&lt;bad&gt;", page)
        self.assertNotIn("q=<bad>", page)

    def test_https_proxy_error_mentions_certificate_hostname(self) -> None:
        page = connection_error_html("https://example.com", True, https_proxy=True)
        self.assertIn("hostname covered by its certificate", page)
        self.assertIn("don&#x27;t disable certificate checks", page)

    def test_waiting_proxy_error_does_not_claim_a_tls_failure(self) -> None:
        page = connection_error_html(
            "https://example.com",
            True,
            https_proxy=True,
            proxy_waiting=True,
        )
        self.assertIn("waiting for a working proxy", page)
        self.assertIn("will not connect directly", page)
        self.assertNotIn("certificate was rejected", page)


if __name__ == "__main__":
    unittest.main()

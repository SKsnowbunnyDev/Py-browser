import csv
import tempfile
import unittest
from pathlib import Path

from py_browser.history_store import load_history_csv, save_history_csv


class HistoryStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.history_path = Path(self.temp_dir.name) / "history" / "history.csv"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_round_trips_history_entries_as_csv(self) -> None:
        entries = [
            {"title": 'A "quoted", title', "url": "https://example.com/?a=1&b=2"},
            {"title": "Café", "url": "https://example.org/"},
        ]

        save_history_csv(entries, self.history_path)

        self.assertEqual(load_history_csv(self.history_path), entries)
        with self.history_path.open(
            "r", newline="", encoding="utf-8"
        ) as history_file:
            rows = list(csv.reader(history_file))
        self.assertEqual(rows[0], ["title", "url"])
        self.assertEqual(len(rows), len(entries) + 1)

    def test_missing_file_loads_as_empty_history(self) -> None:
        self.assertEqual(load_history_csv(self.history_path), [])

    def test_rejects_csv_with_unexpected_headers(self) -> None:
        self.history_path.parent.mkdir(parents=True)
        self.history_path.write_text("url,title\n", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "columns"):
            load_history_csv(self.history_path)

    def test_rejects_csv_rows_with_extra_columns(self) -> None:
        self.history_path.parent.mkdir(parents=True)
        self.history_path.write_text(
            "title,url\nExample,https://example.com,extra\n",
            encoding="utf-8",
        )

        with self.assertRaisesRegex(ValueError, "malformed row"):
            load_history_csv(self.history_path)


if __name__ == "__main__":
    unittest.main()

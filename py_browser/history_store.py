import csv
import os
import tempfile
from pathlib import Path


HISTORY_CSV_PATH = (
    Path(__file__).resolve().parents[1] / "history" / "history.csv"
)
_CSV_FIELDS = ("title", "url")


def load_history_csv(
    path: Path = HISTORY_CSV_PATH,
) -> list[dict[str, str]]:
    if not path.exists():
        return []

    with path.open("r", newline="", encoding="utf-8-sig") as history_file:
        reader = csv.DictReader(history_file)
        if reader.fieldnames != list(_CSV_FIELDS):
            raise ValueError(
                f"History CSV must contain these columns: {', '.join(_CSV_FIELDS)}"
            )

        entries = []
        for row in reader:
            title = row.get("title")
            url = row.get("url")
            if None in row or not isinstance(title, str) or not isinstance(url, str):
                raise ValueError("History CSV contains a malformed row.")
            entries.append({"title": title, "url": url})
        return entries


def save_history_csv(
    entries: list[dict[str, str]],
    path: Path = HISTORY_CSV_PATH,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            newline="",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as history_file:
            temporary_path = Path(history_file.name)
            writer = csv.writer(history_file)
            writer.writerow(_CSV_FIELDS)
            writer.writerows(
                (entry["title"], entry["url"]) for entry in entries
            )
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()

"""The changes a person agreed, as a propose command receives them: a CSV or JSON file, or JSON itself."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from .errors import die


def given(value: str, wanted: str) -> list[dict]:
    """The rows of changes; `wanted` says what a row needs, for the error when there are none."""
    text = value.strip()
    path = None if text.startswith(("[", "{")) else Path(text).expanduser()
    if path and not path.is_file():
        die(f"{value} is neither a file in this conversation nor JSON; {wanted}")
    if path and path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as file:
            rows = list(csv.DictReader(file))
    else:
        try:
            rows = json.loads(path.read_text() if path else text)
        except ValueError as exc:
            die(f"the changes are not valid JSON: {exc}")
        rows = rows.get("changes") if isinstance(rows, dict) else rows
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        die(f"no changes given; {wanted}")
    return rows

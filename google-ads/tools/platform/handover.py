"""What a command leaves for Bob to save (contract ver_1.3: result.json in BOB_RESULT_DIR). Bob decides where a page
goes, gives a proposal its approval hash and prints both; this plugin never writes the wiki itself."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path


def hand_over(kind: str, title: str, body: str, *, files: dict[str, Path] | None = None, **more) -> None:
    """`files`: name in the saved page -> the file. `more`: period, key, or a `proposal` with its changes."""
    folder = os.environ.get("BOB_RESULT_DIR", "")
    if not folder:   # run outside Bob: there is no memory to save to
        return
    result = Path(folder)
    for name, source in (files or {}).items():
        (result / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, result / name)
    (result / "result.json").write_text(json.dumps(
        {"kind": kind, "title": title, "body": body, "files": sorted(files or {}), **more}, default=str))


def table(rows: list[dict], columns: dict[str, str]) -> str:
    """A Markdown table; `columns`: field -> heading."""
    def cell(value: object) -> str:
        return "" if value is None else str(value).replace("|", "/").replace("\n", " ")

    return "\n".join(["| " + " | ".join(columns.values()) + " |", "|" + "---|" * len(columns),
                      *("| " + " | ".join(cell(row.get(field)) for field in columns) + " |" for row in rows)])

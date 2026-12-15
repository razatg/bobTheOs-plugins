"""Markdown tables to print and CSV files to keep."""

from __future__ import annotations

import csv
import re
from pathlib import Path


def table(head: list[str], rows: list[list]) -> list[str]:
    def line(cells) -> str:
        return "| " + " | ".join(str(cell).replace("|", "/").replace("\n", " ") for cell in cells) + " |"
    return [line(head), "|" + "---|" * len(head), *(line(row) for row in rows)]


def amount(value: float | None, places: int = 0) -> str:
    """A number to read: thousands separated. "NA" when there is none, which is not the same as 0."""
    if value is None:
        return "NA"
    return f"{round(value, places) + 0.0:,.{places}f}"


def per(top: float | None, bottom: float | None, scale: float = 1.0) -> float | None:
    return None if top is None or not bottom else top / bottom * scale


def percent(value: float | None, signed: bool = False) -> str:
    return "NA" if value is None else f"{value:{'+' if signed else ''},.1f}%"


def change(now: float | None, before: float | None) -> str:
    return "NA" if now is None or not before else percent((now - before) / before * 100, signed=True)


def save(path: Path, rows: list[dict], fields: list[str]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "" if v is None else round(v, 4) if isinstance(v, float) else v
                             for k, v in row.items()})
    return path


def chosen(wanted: str, identity: str, name: str) -> bool:
    """Whether an entity is one asked for: ids (comma separated), or part of its name. Nothing asked: all are."""
    wanted = wanted.strip()
    if not wanted:
        return True
    if re.fullmatch(r"\d+(\s*,\s*\d+)*", wanted):
        return identity in re.split(r"\s*,\s*", wanted)
    return wanted.lower() in name.lower()


def shown(count: int, top: int) -> list[str]:
    return [f"Showing {top} of {count}; every row is in the file."] if count > top else []

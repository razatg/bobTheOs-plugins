"""`fetch --report <name>.json`: pull a DV360 report the agent defined, so Google groups and sums the data the way
the question needs. The file's name becomes the dataset's name, read with load() like any other.

    {"type": "STANDARD", "dimensions": ["date", "insertion_order_id", "insertion_order", "currency"],
     "metrics": ["impressions", "spend"]}

Dimensions and metrics are the plugin's own column names (dv360/datasets.py): the ones it knows how to read from
Google's file. A report with spend names the currency, so amounts in two currencies are never added up. A report
with date gives one row per day: its name ends in _daily.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from dv360.datasets import DATASETS, DIMENSIONS, METRICS, REPORT_FILE, own_definition
from dv360.paths import pulls_dir

TYPES = ("STANDARD", "YOUTUBE", "REACH", "INVENTORY_AVAILABILITY")
NAME = re.compile(r"[a-z][a-z0-9_]{2,60}")


def own_report(file: str) -> str:
    """Check the agent's report, keep it with the advertiser's data, and give the dataset's name."""
    path = Path(file).expanduser()
    if not path.is_file() or path.suffix != ".json":
        raise ValueError(f"{file} is not a .json file in this conversation")
    try:
        given = json.loads(path.read_text())
    except ValueError as exc:
        raise ValueError(f"{path.name} is not valid JSON: {exc}") from None
    problems = problems_in(path.stem, given)
    if problems:
        raise ValueError("the report was not run:\n" + "\n".join(f"- {problem}" for problem in problems))
    folder = pulls_dir() / path.stem
    folder.mkdir(parents=True, exist_ok=True)
    (folder / REPORT_FILE).write_text(json.dumps(given, indent=1))
    own_definition(path.stem)
    return path.stem


def problems_in(name: str, given) -> list[str]:
    if not isinstance(given, dict):
        return ['give an object: {"type": ..., "dimensions": [...], "metrics": [...]}']
    dimensions, metrics = given.get("dimensions") or [], given.get("metrics") or []
    checks = (_name(name), _type(given.get("type")), _known("dimensions", dimensions, DIMENSIONS),
              _known("metrics", metrics, METRICS), _currency(dimensions, metrics), _daily(name, dimensions),
              _extra(given))
    return [problem for problem in checks if problem]


def _name(name: str) -> str:
    if not NAME.fullmatch(name):
        return "name the file in lower-case letters, digits and _ (it becomes the dataset's name)"
    return f"{name} is one of the plugin's own datasets: give yours another name" if name in DATASETS else ""


def _type(value) -> str:
    return "" if value in TYPES else f"type is one of: {', '.join(TYPES)}"


def _known(part: str, names, known: dict) -> str:
    if not isinstance(names, list) or not names:
        return f"{part}: a list of one or more of {', '.join(known)}"
    unknown = [str(name) for name in names if name not in known]
    if unknown:
        return f"{part} the plugin reads are {', '.join(known)}; not {', '.join(unknown)}"
    return "" if len(set(names)) == len(names) else f"{part}: each once"


def _currency(dimensions, metrics) -> str:
    money = isinstance(metrics, list) and "spend" in metrics
    return "a report with spend has the currency dimension too" if money and "currency" not in dimensions else ""


def _daily(name: str, dimensions) -> str:
    daily = isinstance(dimensions, list) and "date" in dimensions
    return "" if daily == name.endswith("_daily") else "a report with date has a name ending in _daily, and only such a report"


def _extra(given: dict) -> str:
    extra = sorted(set(given) - {"type", "dimensions", "metrics"})
    return f"only type, dimensions and metrics; not {', '.join(extra)}" if extra else ""

"""The `script` command: run a script on the account's data with this library, check what it hands to output(),
and show the tables only if every check passes (dv360.output). Reading the pulled files directly is refused."""

from __future__ import annotations

import contextlib
import io
import re
import runpy
import sys
import traceback
import warnings
from pathlib import Path

from . import guard
from .data import LoadError
from .output import LOADED, NAMED, SHOWN, check_all
from .paths import NoAdvertiser, now, pulls_dir, results_dir

SHOWN_ROWS, SHOWN_NAMES = 50, 20
NO_ROWS = ("No rows. The script's own filter may have matched nothing: check it before saying there is none. To "
           "pick rows by name use named()")


PLUGIN = Path(__file__).resolve().parents[2]


def main(file: str) -> int:
    path = script_path(file)
    if path is None:
        print(f"error: {file} is not a Python script in this conversation, nor one of the plugin's examples "
              "(skills/*/examples/)", file=sys.stderr)
        return 2
    LOADED.clear()
    SHOWN.clear()
    NAMED.clear()
    printed = io.StringIO()
    try:
        with guard.watched(pulls_dir()):
            failure = _run(path, printed)
    except NoAdvertiser as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if failure:
        print(failure, file=sys.stderr)
        return 1
    shown = check_all()
    problems = [(item.title, problem) for item in shown for problem in item.problems]
    if problems:
        print("Nothing is shown: the checks failed. Fix the script and run it again.\n", file=sys.stderr)
        for title, problem in problems:
            print(f"- {title}: {problem}", file=sys.stderr)
        return 1
    print(_report(shown, printed.getvalue()))
    return 0


def script_path(file: str) -> Path | None:
    """A script written in this conversation, or one of the plugin's own examples, run as it is: by its path in the
    plugin or just its name (budget_pacing.py)."""
    given = Path(file).expanduser()
    inside = [path for path in (PLUGIN / file, *sorted(PLUGIN.glob(f"skills/*/examples/{given.name}")))
              if path.resolve().is_relative_to(PLUGIN)]
    path = next((path for path in (given, *inside) if path.is_file()), None)
    return path if path and path.suffix == ".py" else None


def _run(path: Path, printed: io.StringIO) -> str:
    # pandas 2 on Python 3.14 takes every `df["x"] = ...` for chained assignment; it isn't, and the noise misleads.
    warnings.filterwarnings("ignore", message="ChainedAssignmentError", category=FutureWarning)
    try:
        with contextlib.redirect_stdout(printed):
            runpy.run_path(str(path), run_name="__main__")
    except (LoadError, NoAdvertiser, guard.DirectReadError) as exc:
        return f"error: {exc}"
    except SystemExit as exc:
        return "" if exc.code in (None, 0) else f"error: the script stopped with exit code {exc.code}"
    except Exception:
        lines = traceback.format_exc().strip().splitlines()
        return "error: the script failed:\n" + "\n".join(lines[-12:])
    return ""


def _report(shown, printed: str) -> str:
    folder = results_dir() / now().strftime("%Y%m%dT%H%M%S")
    parts = []
    for number, item in enumerate(shown, 1):
        folder.mkdir(parents=True, exist_ok=True)
        saved = folder / f"{number}-{_slug(item.title)}.csv"
        item.table.to_csv(saved, index=False)
        rows = len(item.table)
        head = item.table.head(SHOWN_ROWS)
        more = f"\n\n{rows - SHOWN_ROWS} more rows in {saved}" if rows > SHOWN_ROWS else f"\n\nSaved: {saved}"
        checked = _summary(item.checked) if rows else NO_ROWS
        parts.append(f"## {item.title}\n\n{markdown(head)}{more}\n\nChecked: {checked}.")
    if not shown:
        parts.append("The script handed no table to output(), so nothing was checked.")
    if LOADED:
        parts.append(_sources())
    for text, names in NAMED.items():
        rest = f"; and {len(names) - SHOWN_NAMES} more" if len(names) > SHOWN_NAMES else ""
        parts.append(f"Names with {text!r}: {'; '.join(names[:SHOWN_NAMES])}{rest}.")
    if printed.strip():
        parts.append("Printed by the script (not checked: numbers for the answer go through output()):\n\n"
                     + printed.strip()[-4000:])
    return "\n\n".join(parts)


def _sources() -> str:
    """Which data the tables are from, once each: the dates it covers, when it was pulled, and the currency."""
    found = {f"{item.dataset} {item.period} (pulled {item.pulled_at:%Y-%m-%d %H:%M}"
             + (f", money in {item.currency}" if item.currency else "") + ")" for item in LOADED}
    return "Data: " + "; ".join(sorted(found)) + "."


def _summary(checked: list[str]) -> str:
    """"spend = spend of delivery_daily 2026-12-07..2026-12-13", ... -> one line per source, ratios counted."""
    if not checked:
        return "nothing to check (no totals or ratios)"
    sources: dict[str, list[str]] = {}
    for line in checked:
        if " = " in line:
            column, source = line.split(" = ", 1)
            sources.setdefault(source.split(" of ", 1)[1], []).append(column)
    parts = [f"{', '.join(columns)} add up to {source}" for source, columns in sources.items()]
    within = [line.split(" within")[0] for line in checked if line.endswith("within the total")]
    if within:
        parts.append(f"{', '.join(within)} within the data's totals")
    ratios = [line.split(" recomputed")[0] for line in checked if line.endswith(" recomputed")]
    if ratios:
        parts.append(f"{len(ratios)} ratios recomputed ({', '.join(ratios)})")
    return "; ".join(parts)


def markdown(table) -> str:
    columns = [str(column) for column in table.columns]
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    for _, row in table.iterrows():
        lines.append("| " + " | ".join(_cell(value) for value in row) + " |")
    return "\n".join(lines)


def _cell(value) -> str:
    if isinstance(value, float):
        if value != value:   # NaN
            return ""
        return f"{value:,.0f}" if value.is_integer() else f"{value:,.2f}" if abs(value) >= 1 else f"{value:.4g}"
    return str(value).replace("|", "/").replace("\n", " ")


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "table"

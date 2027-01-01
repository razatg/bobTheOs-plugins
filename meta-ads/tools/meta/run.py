"""`script --file <it>.py`: run a script written for this question on the saved reports, then show the tables it
handed to output() that pass the checks (output.py). A table that fails shows nothing: the script is fixed first."""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import numbers
import re
import runpy
import sys
import traceback
from pathlib import Path

from .data import LoadError, folder
from .output import LOADED, PEOPLE, SHOWN, check_all

PLUGIN = Path(__file__).resolve().parents[2]
SHOWN_ROWS = 50


def main(file: str) -> int:
    path = script_path(file)
    if path is None:
        print(f"error: {file} is not a Python script in this conversation, nor one of the plugin's examples "
              "(skills/*/examples/)", file=sys.stderr)
        return 2
    LOADED.clear()
    PEOPLE.clear()
    SHOWN.clear()
    printed = io.StringIO()
    failure = _run(path, printed)
    if failure:
        print(failure, file=sys.stderr)
        return 1
    shown = check_all()
    problems = [f"- {item.title}: {problem}" for item in shown for problem in item.problems]
    if problems:
        print("error: not shown, the tables failed their checks:\n" + "\n".join(problems), file=sys.stderr)
        return 1
    print(_report(shown, printed.getvalue()))
    return 0


def script_path(file: str) -> Path | None:
    """A script written in this conversation, or one of the plugin's own examples, by its path or just its name."""
    given = Path(file).expanduser()
    inside = [path for path in (PLUGIN / file, *sorted(PLUGIN.glob(f"skills/*/examples/{given.name}")))
              if path.resolve().is_relative_to(PLUGIN)]
    path = next((path for path in (given, *inside) if path.is_file()), None)
    return path if path and path.suffix == ".py" else None


def _run(path: Path, printed: io.StringIO) -> str:
    try:
        with contextlib.redirect_stdout(printed):
            runpy.run_path(str(path), run_name="__main__")
    except LoadError as exc:
        return f"error: {exc}"
    except SystemExit as exc:
        return "" if exc.code in (None, 0) else f"error: the script stopped with exit code {exc.code}"
    except Exception:
        return "error: the script failed:\n" + "\n".join(traceback.format_exc().strip().splitlines()[-12:])
    return ""


def _report(shown, printed: str) -> str:
    saved_in = folder() / "script-results" / dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    parts = []
    for number, item in enumerate(shown, 1):
        saved_in.mkdir(parents=True, exist_ok=True)
        saved = saved_in / f"{number}-{re.sub(r'[^a-z0-9]+', '-', item.title.lower()).strip('-')[:60] or 'table'}.csv"
        item.table.to_csv(saved, index=False)
        rows = len(item.table)
        more = f"{rows - SHOWN_ROWS} more rows in {saved}" if rows > SHOWN_ROWS else f"Saved: {saved}"
        checked = "; ".join(item.checked) or ("nothing to check (no totals or ratios)" if rows else
                                              "no rows: the script's own filter may have matched nothing")
        parts.append(f"## {item.title}\n\n{markdown(item.table.head(SHOWN_ROWS))}\n\n{more}\n\nChecked: {checked}.")
    if not shown:
        parts.append("The script handed no table to output(), so nothing was checked.")
    if printed.strip():
        parts.append("Printed by the script (not checked: numbers for the answer go through output()):\n\n"
                     + printed.strip()[-4000:])
    return "\n\n".join(parts)


def markdown(table) -> str:
    lines = ["| " + " | ".join(str(column) for column in table.columns) + " |", "|" + "---|" * len(table.columns)]
    lines += ["| " + " | ".join(_cell(value) for value in row) + " |" for _, row in table.iterrows()]
    return "\n".join(lines)


def _cell(value) -> str:
    if isinstance(value, numbers.Integral) and not isinstance(value, bool):
        return f"{int(value):,}"
    if isinstance(value, float):
        if value != value:
            return ""
        return f"{value:,.0f}" if value.is_integer() else f"{value:,.2f}" if abs(value) >= 1 else f"{value:.4g}"
    return str(value).replace("|", "/").replace("\n", " ")

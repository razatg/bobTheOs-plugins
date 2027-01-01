"""What a script shows, and the checks it passes first.

    output(table, "Spend by campaign")                 a whole breakdown: its totals must equal the report's
    output(top5, "Top 5 by cost per install", part=True)   a part of one (filtered, top N): must not exceed them

After the script, `script` checks every table handed to output():
  - totals add up: each measure that adds up (amount_spent, impressions, clicks, mobile_app_install ...) sums to
    the total of a report the script loaded (or of several together, two periods side by side); to no more than
    it, for a part. Catches rows counted twice and bad joins.
  - ratios recomputed: cpm, ctr_percent, cost_per_install and the rest are worked out again from the row's own
    totals (reports.yaml) and must match. Catches averaged ratios.
  - reach and frequency are as Meta gave them: people can't be added up across days, ads or platforms, so each value
    shown must be one of the loaded report's own.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from itertools import combinations

from .measures import NOT_SUMMED, RATIOS, SUMMED

OTHER_WORDS = {"per", "rate", "percent", "pct", "avg", "average", "mean", "median", "change", "delta", "diff",
               "share", "ratio", "growth", "index", "rank", "lift", "max", "min", "std", "pp", "vs", "cost"}


@dataclass
class Shown:
    title: str
    table: object
    part: bool
    problems: list[str] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)


LOADED: dict[str, dict[str, float]] = {}      # file: its totals
PEOPLE: dict[str, set[float]] = {}            # reach, frequency: every value the loaded reports hold
SHOWN: list[Shown] = []


def note_load(file: str, frame) -> None:
    LOADED[file] = {column: float(frame[column].sum()) for column in SUMMED if column in frame.columns}
    for column in NOT_SUMMED:
        if column in frame.columns:
            PEOPLE.setdefault(column, set()).update(round(float(value), 4) for value in frame[column].dropna())


def output(table, title: str, part: bool = False) -> None:
    """Show this table in the answer, after the checks. part=True: it is a part of a breakdown (filtered, top N)."""
    import pandas as pd

    if not isinstance(table, pd.DataFrame):
        table = pd.DataFrame(table)
    named = any(name is not None for name in table.index.names)
    SHOWN.append(Shown(str(title), table.reset_index(drop=not named), bool(part)))


def check_all() -> list[Shown]:
    for shown in SHOWN:
        for column in shown.table.columns:
            if _numeric(shown.table[column]):
                _total(shown, str(column))
                _ratio(shown, str(column))
                _people(shown, str(column))
    return SHOWN


def base_of(column: str, names) -> str | None:
    """The measure a column holds (amount_spent_before -> amount_spent), or None for a ratio, change or other."""
    name = column.lower()
    for base in sorted(names, key=len, reverse=True):
        match = re.search(rf"(^|_){base}(_|$)", name)
        if match:
            rest = set((name[:match.start()] + "_" + name[match.end():]).split("_"))
            return None if OTHER_WORDS & rest else base
    return None


def _total(shown: Shown, column: str) -> None:
    base = base_of(column, SUMMED)
    if base is None or base_of(column, RATIOS):
        return
    value, found = float(shown.table[column].sum()), _wholes(base)
    if not found:
        shown.problems.append(f"{column}: no report the script loaded has {base}; numbers come from meta.load")
        return
    near = lambda total: 0.01 * max(len(shown.table), 1) + 0.001 * abs(total)
    if shown.part:
        biggest = max(total for _, total in found)
        if value <= biggest + near(biggest):
            shown.checked.append(f"{column} within the report's total")
        else:
            shown.problems.append(f"{column} adds up to {value:,.2f}, more than the reports hold ({_listed(found)}): "
                                  "some rows are counted twice")
        return
    match = next((label for label, total in found if abs(value - total) <= near(total)), None)
    if match:
        shown.checked.append(f"{column} = {base} of {match}")
    else:
        shown.problems.append(f"{column} adds up to {value:,.2f}, but the reports loaded total {_listed(found)}. More "
                              "means rows counted twice; less means rows left out. If this table is only part of a "
                              "breakdown (filtered, top N), pass part=True")


def _wholes(base: str) -> list[tuple[str, float]]:
    """Every total a whole breakdown may add up to: one loaded report, or several together."""
    files = sorted(file for file, totals in LOADED.items() if base in totals)[:8]
    return [(" + ".join(chosen), sum(LOADED[file][base] for file in chosen))
            for size in range(1, len(files) + 1) for chosen in combinations(files, size)]


def _ratio(shown: Shown, column: str) -> None:
    name = base_of(column, RATIOS)
    if name is None:
        return
    suffix = column[column.index(name) + len(name):]
    top, bottom, scale = RATIOS[name]
    numerator, denominator = f"{top}{suffix}", f"{bottom}{suffix}"
    if numerator not in shown.table.columns or denominator not in shown.table.columns:
        return
    wrong = [f"row {index}: {row[column]} but {numerator} / {denominator} gives {row[numerator] / row[denominator] * scale:,.4g}"
             for index, row in shown.table.iterrows()
             if _number(row[column]) and _number(row[numerator]) and _number(row[denominator]) and row[denominator]
             and not _close(float(row[column]), row[numerator] / row[denominator] * scale)]
    if wrong:
        shown.problems.append(f"{column} doesn't match its row's totals ({'; '.join(wrong[:3])}). Work ratios out "
                              "from totals (meta.totals, meta.add_ratios), never by averaging")
    else:
        shown.checked.append(f"{column} recomputed")


def _people(shown: Shown, column: str) -> None:
    base = base_of(column, NOT_SUMMED)
    if base is None:
        return
    held = PEOPLE.get(base, set())
    made = [value for value in shown.table[column].dropna() if round(float(value), 4) not in held]
    if made:
        shown.problems.append(f"{column} has values no loaded report holds ({', '.join(f'{v:,.4g}' for v in made[:3])}):"
                              f" {base} counts people, so it can't be added up or averaged across rows. Pull a report "
                              "at the level and period the table shows")
    else:
        shown.checked.append(f"{column} as Meta gave it")


def _close(value: float, want: float) -> bool:
    if math.isnan(value):
        return False
    places = next((p for p in range(7) if abs(value - round(value, p)) < 1e-9), 7)
    return abs(value - want) <= 0.5 * 10 ** -places + 1e-9 or abs(value - want) <= 0.005 * abs(want)


def _number(value) -> bool:
    try:
        return not math.isnan(float(value))
    except (TypeError, ValueError):
        return False


def _numeric(series) -> bool:
    import pandas as pd

    return pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)


def _listed(found) -> str:
    return "; ".join(f"{total:,.2f} in {label}" for label, total in found[:4])

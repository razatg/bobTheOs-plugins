"""What a script shows, and the checks it passes first.

    output(table, "CPA by campaign")                  a whole breakdown: its totals must equal the data's
    output(top5, "Top 5 by CPA", part=True)           a part of one (filtered, top N): must not exceed them

After the script, `script` checks every table handed to output():
  - totals add up: each additive column (cost, clicks, installs, conversions ...) sums to the total of the same
    column in data the script loaded, for a whole breakdown; to no more than it, for a part. Catches rows counted
    twice, bad joins and overlapping data.
  - ratios recomputed: each CPA, CPI, CPC, CPM, CTR, CTI or conversion-rate column is worked out again from the
    row's own totals and must match (to the decimals shown). Catches averaged ratios and ratios the wrong way round.
Reading the data's files directly, not through load(), is refused while the script runs (gads.guard).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .metrics import ADDITIVE, RATIOS

OTHER_WORDS = {"per", "rate", "percent", "pct", "avg", "average", "mean", "median", "change", "delta", "diff",
               "share", "ratio", "growth", "index", "rank", "lift", "max", "min", "std", "pp", "vs",
               *{word for name in RATIOS for word in name.split("_")}}
LOOSE_RATIOS = {"ctr": ("clicks", "impressions"), "cti": ("installs", "clicks"),
                "conversion_rate": ("goal_conversions", "clicks")}   # shown as a share or a percent: either passes


@dataclass
class Loaded:
    dataset: str
    period: str
    totals: dict[str, float]


@dataclass
class Shown:
    title: str
    table: object
    part: bool
    problems: list[str] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)


LOADED: list[Loaded] = []
SHOWN: list[Shown] = []
NAMED: dict[str, list[str]] = {}          # what named() looked for: the names it matched


def note_load(dataset: str, period, frame) -> None:
    from .metrics import with_goal

    frame = with_goal(frame)
    LOADED.append(Loaded(dataset, str(period), {column: float(frame[column].sum()) for column in ADDITIVE
                                                if column in frame.columns}))


def note_names(text: str, names: list[str]) -> None:
    NAMED[text] = sorted({*NAMED.get(text, []), *names})


def output(table, title: str, part: bool = False) -> None:
    """Show this table in the answer, after the checks. part=True: it is a part of a breakdown (filtered, top N)."""
    import pandas as pd

    if not isinstance(table, pd.DataFrame):
        table = pd.DataFrame(table)
    SHOWN.append(Shown(str(title), table.reset_index(drop=not _named_index(table)), bool(part)))


def check_all() -> list[Shown]:
    for shown in SHOWN:
        _totals(shown)
        _ratios(shown)
    return SHOWN


def additive_base(column: str) -> str | None:
    """The additive measure a column holds (cost_before -> cost), or None for a ratio, change or other value."""
    name = column.lower()
    for base in ADDITIVE:
        match = re.search(rf"(^|_){base}(_|$)", name)
        if match:
            rest = (name[:match.start()] + "_" + name[match.end():]).split("_")
            return None if OTHER_WORDS & set(rest) else base
    return None


def _totals(shown: Shown) -> None:
    for column in shown.table.columns:
        base = additive_base(str(column))
        if base is None or not _numeric(shown.table[column]):
            continue
        value = float(shown.table[column].sum())
        found = _whole(base)
        if not found:
            shown.problems.append(f"{column}: no data the script loaded has {base}; numbers come from gads.load")
            continue
        slack = _rounding(shown.table[column]) * max(len(shown.table), 1)
        near = lambda total: slack + 0.001 * abs(total)
        if shown.part:
            if value <= max(total for _, total in found) + near(max(total for _, total in found)):
                shown.checked.append(f"{column} within the total")
            else:
                shown.problems.append(f"{column} adds up to {value:,.2f}, more than the data holds "
                                      f"({_listed(found)}): some rows are counted twice")
            continue
        match = next((label for label, total in found if abs(value - total) <= near(total)), None)
        if match:
            shown.checked.append(f"{column} = {base} of {match}")
        else:
            shown.problems.append(f"{column} adds up to {value:,.2f}, but the data loaded totals {_listed(found)}. "
                                  f"More means rows counted twice; less means rows left out. If this table is only "
                                  f"part of a breakdown (filtered, top N), pass part=True")


def _whole(base: str) -> list[tuple[str, float]]:
    """Every total a whole breakdown may add up to: one dataset over one period it loaded, or over several of its
    periods together (a table of two weeks). Loading the same period twice counts once."""
    from itertools import combinations

    by_dataset: dict[str, dict[str, float]] = {}
    for load in LOADED:
        if base in load.totals:
            by_dataset.setdefault(load.dataset, {})[load.period] = load.totals[base]
    found = []
    for dataset, periods in by_dataset.items():
        names = sorted(periods)[:8]
        for size in range(1, len(names) + 1):
            for chosen in combinations(names, size):
                found.append((f"{dataset} {' + '.join(chosen)}", sum(periods[name] for name in chosen)))
    return found


def _ratios(shown: Shown) -> None:
    table = shown.table
    for column in table.columns:
        found = _ratio_inputs(str(column), table)
        if not found:
            continue
        numerator, denominator, scales = found
        wrong = []
        for index, row in table.iterrows():
            value, top, bottom = row[column], row[numerator], row[denominator]
            if not _number(value) or not _number(top) or not _number(bottom):
                continue
            if bottom == 0:
                continue
            expected = [top / bottom * scale for scale in scales]
            if not any(_close(float(value), want) for want in expected):
                wrong.append(f"row {index}: {value} but {numerator} / {denominator} gives {expected[-1]:,.4g}")
        if wrong:
            shown.problems.append(f"{column} doesn't match its row's totals ({'; '.join(wrong[:3])}"
                                  f"{f'; and {len(wrong) - 3} more' if len(wrong) > 3 else ''}). Work ratios out from "
                                  f"totals (gads.totals, gads.add_ratios), never by averaging")
        else:
            shown.checked.append(f"{column} recomputed")


def _ratio_inputs(column: str, table) -> tuple[str, str, tuple[float, ...]] | None:
    name = column.lower()
    candidates = [(ratio, top, bottom, (scale,)) for ratio, (top, bottom, scale) in RATIOS.items()]
    candidates += [(ratio, top, bottom, (1, 100)) for ratio, (top, bottom) in LOOSE_RATIOS.items()]
    for ratio, top, bottom, scales in sorted(candidates, key=lambda item: -len(item[0])):
        match = re.search(rf"(^|_){ratio}(_|$)", name)
        if not match:
            continue
        before, after = column[:match.start() + len(match.group(1))], column[match.end() - len(match.group(2)):]
        pairs = [(f"{before}{top}{after}", f"{before}{bottom}{after}")]
        if "goal_conversions" in (top, bottom):
            from .account import primary_goal

            pairs.append(tuple(f"{before}{part.replace('goal_conversions', primary_goal())}{after}"
                               for part in (top, bottom)))
        for numerator, denominator in pairs:
            if numerator in table.columns and denominator in table.columns:
                return numerator, denominator, scales
        return None
    return None


def _close(value: float, want: float) -> bool:
    if math.isnan(value):
        return False
    return abs(value - want) <= 0.5 * 10 ** -_decimals(value) + 1e-9 or abs(value - want) <= 0.005 * abs(want)


def _decimals(value: float) -> int:
    for places in range(7):
        if abs(value - round(value, places)) < 1e-9:
            return places
    return 7


def _rounding(series) -> float:
    places = max((_decimals(float(value)) for value in series if _number(value)), default=0)
    return 0.5 * 10 ** -places if places < 7 else 0.0


def _number(value) -> bool:
    try:
        return not math.isnan(float(value))
    except (TypeError, ValueError):
        return False


def _numeric(series) -> bool:
    import pandas as pd

    return pd.api.types.is_numeric_dtype(series)


def _named_index(table) -> bool:
    return any(name is not None for name in table.index.names)


def _listed(found) -> str:
    return "; ".join(f"{total:,.2f} in {label}" for label, total in found[:4])

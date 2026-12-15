"""`reach`: unique people reached and how often, as Google works them out for exactly this period and level."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from .helpers.dates import today
from .helpers.periods import PeriodError, Window, days, label
from .queries import REACH, Queries
from .report import HEADS, LEVELS
from .tables import amount, chosen, save, shown, table

LONGEST = 92                         # days: Google shows no reach for a longer period
DELAY = 3                            # days until reach is complete


def run(queries: Queries, window: Window, level: str, name: str, top: int, out: Path) -> str:
    if days(window) > LONGEST:
        raise PeriodError(f"Google gives reach for at most {LONGEST} days; {label(window)} is {days(window)}")
    column = LEVELS[level]
    rows = [row for row in queries.fetch(REACH[level], [window])[0].rows
            if chosen(name, row[f"{column}_id"], row[column])]
    late = window[1] >= today() - dt.timedelta(days=DELAY)
    wait = f"Reach takes up to {DELAY} days to complete, so this period may still be incomplete."
    if not rows:
        return f"DV360 reports no reach for {label(window)}." + (f" {wait}" if late else "")
    rows.sort(key=lambda row: row["reach"] or 0, reverse=True)
    file = save(out / f"reach-{level}-{window[0]}_{window[1]}.csv", rows,
                [f"{column}_id", column, "reach", "frequency"])
    notes = ["Never add reach up: the same person can be in several rows."]
    if late:
        notes.append(wait)
    if any(row["reach"] is None for row in rows):
        notes.append("NA: Google gave no reach there, often because it had too few impressions.")
    lines = [f"# DV360 unique reach: {label(window)}", "",
             *table([HEADS[level], "unique reach", "average frequency"],
                    [[r[column] or r[f"{column}_id"], amount(r["reach"]), amount(r["frequency"], 2)]
                     for r in rows[:top]]), *shown(len(rows), top)]
    return "\n".join(lines + [""] + [f"- {note}" for note in notes] + [f"- File: {file}"])

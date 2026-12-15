"""Which dates a command covers: the same --period, --from/--to and --vs as meta-ads (tools/report.py there)."""

from __future__ import annotations

import datetime as dt

from .dates import resolve_period_dates, today
from .errors import CommandError

Window = tuple[dt.date, dt.date]


class PeriodError(ValueError):
    """The dates asked for cannot be used; the message says why."""


def windows(period: str = "", start: str = "", end: str = "", vs: str = "") -> list[Window]:
    """The period asked for and, when there is one, the period to compare it with (at most two)."""
    if start or end:
        if not (start and end):
            raise PeriodError("give both --from and --to (YYYY-MM-DD)")
        found = [(_day(start), _day(end))]
    elif period:
        found = _named(period)
    else:
        raise PeriodError("give --period (e.g. 'last week', 'yesterday', 'wow', 'mtd', '2026-11-27') "
                          "or --from and --to")
    if vs:
        found = found[:1] + [_against(found[0], vs)]
    for first, last in found:
        if first > last:
            raise PeriodError(f"the period {first} to {last} ends before it starts")
        if last > today():
            raise PeriodError(f"the period {first} to {last} ends after today")
    return found[:2]


def days(window: Window) -> int:
    return (window[1] - window[0]).days + 1


def label(window: Window) -> str:
    return str(window[0]) if window[0] == window[1] else f"{window[0]} to {window[1]}"


def _named(period: str) -> list[Window]:
    try:
        return resolve_period_dates(period)
    except CommandError as exc:
        raise PeriodError(f"{exc.message}. Use a Bob period word or --from/--to.") from None


def _day(text: str) -> dt.date:
    try:
        return dt.date.fromisoformat(text.strip())
    except ValueError:
        raise PeriodError(f"'{text}' is not a date; use YYYY-MM-DD") from None


def _against(current: Window, vs: str) -> Window:
    if vs == "previous":
        return current[0] - dt.timedelta(days=days(current)), current[0] - dt.timedelta(days=1)
    if ".." in vs:
        first, last = vs.split("..", 1)
        return _day(first), _day(last)
    return _named(vs)[0]

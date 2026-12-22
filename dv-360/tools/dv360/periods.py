"""Named periods, resolved against today (paths.today). Every function returns a Period: an inclusive date range.

    periods.last_week()          the last full ISO week, Monday to Sunday
    periods.week_before_last()
    periods.iso_week(50, 2026)
    periods.yesterday(), periods.same_day_last_week()
    periods.last_days(7)         the 7 days ending yesterday
    periods.month_to_date(), periods.same_days_last_month()
    periods.month(2026, 11), periods.last_month()
    periods.between("2026-12-01", "2026-12-07")
    period.before()              the same number of days just before it
"""

from __future__ import annotations

import calendar
import datetime as dt
from dataclasses import dataclass

from .paths import today

DAY = dt.timedelta(days=1)


@dataclass(frozen=True)
class Period:
    start: dt.date
    end: dt.date

    def __post_init__(self):
        if self.start > self.end:
            raise ValueError(f"a period starts on or before it ends, not {self.start}..{self.end}")

    @property
    def days(self) -> list[dt.date]:
        return [self.start + DAY * i for i in range((self.end - self.start).days + 1)]

    def before(self) -> "Period":
        length = self.end - self.start
        return Period(self.start - length - DAY, self.start - DAY)

    def __str__(self) -> str:
        return f"{self.start}..{self.end}"


def between(start, end) -> Period:
    return Period(_date(start), _date(end))


def day(value) -> Period:
    return between(value, value)


def yesterday() -> Period:
    return day(today() - DAY)


def same_day_last_week() -> Period:
    return day(today() - DAY * 8)


def last_days(count: int) -> Period:
    end = today() - DAY
    return Period(end - DAY * (count - 1), end)


def iso_week(week: int, year: int | None = None) -> Period:
    monday = dt.date.fromisocalendar(year or today().isocalendar().year, week, 1)
    return Period(monday, monday + DAY * 6)


def last_week() -> Period:
    sunday = today() - DAY * today().isoweekday()
    return Period(sunday - DAY * 6, sunday)


def week_before_last() -> Period:
    return last_week().before()


def month(year: int, number: int) -> Period:
    return Period(dt.date(year, number, 1), dt.date(year, number, calendar.monthrange(year, number)[1]))


def last_month() -> Period:
    first = today().replace(day=1)
    previous = first - DAY
    return month(previous.year, previous.month)


def month_to_date() -> Period:
    end = today() - DAY
    return Period(end.replace(day=1), end)


def same_days_last_month() -> Period:
    """The first days of last month, as many as month_to_date has (fewer if last month is shorter)."""
    current = month_to_date()
    previous = month(*_previous_month(current.start))
    count = min(len(current.days), len(previous.days))
    return Period(previous.start, previous.start + DAY * (count - 1))


def _previous_month(first: dt.date) -> tuple[int, int]:
    back = first - DAY
    return back.year, back.month


def _date(value) -> dt.date:
    return value if isinstance(value, dt.date) else dt.date.fromisoformat(str(value))


def as_period(value) -> Period:
    """A Period, or "YYYY-MM-DD..YYYY-MM-DD", or a (start, end) pair."""
    if isinstance(value, Period):
        return value
    if isinstance(value, str) and ".." in value:
        return between(*value.split("..", 1))
    if isinstance(value, (tuple, list)) and len(value) == 2:
        return between(*value)
    if isinstance(value, (str, dt.date)):
        return day(value)
    raise ValueError(f"not a period: {value!r}; use periods.last_week() or 'YYYY-MM-DD..YYYY-MM-DD'")

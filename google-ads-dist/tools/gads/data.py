"""Reading pulled data: the only way a script gets Google Ads numbers.

    load("campaign_daily", periods.last_week())     one row per campaign and day, for exactly that week
    load("campaign_network_period", period)         a whole-period query: pulled for exactly that period
    latest("bid_budget_inputs")                     the account as it is now: the newest pull, from today
    inventory()                                     what is pulled, by query and dates

load() gives every day once. Two pulls can cover the same day (a re-pull, or overlapping ranges); the newer one is
used for that day and the older one ignored, so nothing is counted twice. Cost is in the account's currency, never
micros (the queries convert it). A day with no pull, or data pulled too early, stops the script with what to fetch.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from pathlib import Path

from . import guard
from .paths import QUERIES, QUERY_FILE, changed_at, raw_dir, today
from .periods import Period, as_period

FILE = re.compile(r"^(?P<account>\d+)_(?P<start>\d{4}-\d{2}-\d{2})_(?P<end>\d{4}-\d{2}-\d{2})_(?P<run>[0-9T-]+)\.csv$")
TEXT_COLUMN = re.compile(r"(^|_)(id|name|status|network|date|type|label|text|url|email|operation|fields|reasons|"
                         r"resource|changed_at|mime|category|action)($|_)")
CHANGES = "change_history"
CURRENT = ("ad_group_inventory", "bid_budget_inputs", "campaign_setup", "campaign_targeting", "creative_image_inventory",
           "creative_text_inventory", "creative_video_inventory")   # the account as it is now: read with latest()


class LoadError(Exception):
    """The data asked for isn't pulled, or is too old: says what to fetch."""


@dataclass(frozen=True)
class Pull:
    query: str
    start: dt.date
    end: dt.date
    pulled_at: dt.datetime
    path: Path

    def covers(self, day: dt.date) -> bool:
        return self.start <= day <= self.end


def datasets() -> list[str]:
    """The plugin's queries, and the ones the agent wrote for this account (fetch --gaql)."""
    with guard.allowed():
        own = [path.parent.name for path in raw_dir().glob(f"*/{QUERY_FILE}")]
    return sorted({*(path.stem for path in QUERIES.glob("*.sql")), *own})


def pulls(query: str) -> list[Pull]:
    """This account's pulls of one query, newest first."""
    from .account import customer_id

    folder = raw_dir() / query
    found = []
    with guard.allowed():
        names = [path for path in folder.glob("*.csv")] if folder.is_dir() else []
    for path in names:
        match = FILE.match(path.name)
        if match and match["account"] == customer_id():
            found.append(Pull(query, dt.date.fromisoformat(match["start"]), dt.date.fromisoformat(match["end"]),
                              _pulled_at(match["run"], path), path))
    return sorted(found, key=lambda pull: pull.pulled_at, reverse=True)


def load(dataset: str, period):
    """The dataset's rows for exactly this period, as a pandas DataFrame."""
    period = as_period(period)
    _known(dataset)
    if dataset in CURRENT:
        raise LoadError(f"{dataset} is the account as it is now, not a period: use latest({dataset!r})")
    if dataset.endswith("_daily"):
        frame = _daily(dataset, period)
    elif dataset == CHANGES:
        frame = _changes(period)
    else:
        frame = _read(_exact(dataset, period).path)
    from .output import note_load

    note_load(dataset, period, frame)
    return frame


def latest(dataset: str):
    """The newest pull of a dataset that describes the account as it is now (bid_budget_inputs: today's bids and
    budgets). It must have been pulled today, and after the last change Bob made live."""
    _known(dataset)
    found = pulls(dataset)
    if not found or found[0].pulled_at.date() < today():
        raise LoadError(f"{dataset} is not pulled today: run fetch --query {dataset}, then this again")
    changed = changed_at()
    if changed and found[0].pulled_at < changed:
        raise LoadError(f"{dataset} was pulled before a change went live at {changed:%H:%M}: run fetch --query "
                        f"{dataset}, then this again")
    frame = _read(found[0].path)
    from .output import note_load

    note_load(dataset, Period(found[0].start, found[0].end), frame)
    return frame


def latest_all(datasets: list[str]) -> dict:
    """latest() of each dataset, by name; when any can't be used, one LoadError naming every one that can't."""
    found, problems = {}, []
    for dataset in dict.fromkeys(datasets):
        try:
            found[dataset] = latest(dataset)
        except LoadError as exc:
            problems.append(str(exc).split(": run fetch", 1)[0])
    if problems:
        names = [dataset for dataset in dict.fromkeys(datasets) if dataset not in found]
        raise LoadError("; ".join(problems) + ": run " + ", ".join(f"fetch --query {name}" for name in names)
                        + ", then this again")
    return found


def inventory():
    """What is pulled for this account: one row per pull (query, start, end, pulled_at), newest first."""
    import pandas as pd

    rows = [{"query": pull.query, "start": pull.start, "end": pull.end, "pulled_at": pull.pulled_at}
            for query in datasets() for pull in pulls(query)]
    return pd.DataFrame(rows, columns=["query", "start", "end", "pulled_at"])


def _daily(dataset: str, period: Period):
    import pandas as pd

    found = pulls(dataset)
    chosen: dict[Path, list[dt.date]] = {}
    missing = []
    for day in period.days:
        pull = next((pull for pull in found if pull.covers(day)), None)   # newest first: the newer pull wins
        if pull is None:
            missing.append(day)
        else:
            chosen.setdefault(pull.path, []).append(day)
    if missing:
        raise LoadError(f"{dataset} has no data for {_ranges(missing)}: run fetch --query {dataset} "
                        f"--from {missing[0]} --to {missing[-1]}, then this again")
    parts = []
    for path, days in chosen.items():
        frame = _read(path)
        wanted = {day.isoformat() for day in days}
        parts.append(frame[frame["date"].astype(str).str[:10].isin(wanted)])
    return pd.concat(parts, ignore_index=True)


def _changes(period: Period):
    found = [pull for pull in pulls(CHANGES) if pull.start <= period.start and pull.end >= period.end]
    if not found:
        raise LoadError(f"{CHANGES} has no pull covering {period}: run fetch --query {CHANGES} "
                        f"--from {period.start} --to {period.end}, then this again")
    if found[0].pulled_at.date() <= period.end:
        raise LoadError(f"{CHANGES} for {period} was pulled before the period ended: run fetch --query {CHANGES} "
                        f"--from {period.start} --to {period.end}, then this again")
    frame = _read(found[0].path)
    days = frame["changed_at"].astype(str).str[:10]
    return frame[(days >= period.start.isoformat()) & (days <= period.end.isoformat())].reset_index(drop=True)


def _exact(dataset: str, period: Period) -> Pull:
    found = [pull for pull in pulls(dataset) if pull.start == period.start and pull.end == period.end]
    if not found:
        raise LoadError(f"{dataset} sums a whole period, so it needs a pull of exactly {period}: run fetch --query "
                        f"{dataset} --from {period.start} --to {period.end}, then this again")
    return found[0]


def _read(path: Path):
    import pandas as pd

    with guard.allowed():
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    numeric = {}
    for column in frame.columns:
        if not TEXT_COLUMN.search(column):
            numbers = pd.to_numeric(frame[column].replace("", None), errors="coerce")
            if numbers.notna().sum() == (frame[column] != "").sum():   # every value is a number
                numeric[column] = numbers.fillna(0)
    return frame.assign(**numeric)


def _known(dataset: str) -> None:
    if dataset not in datasets():
        raise LoadError(f"no dataset {dataset!r}; there are: {', '.join(datasets())}")


def _pulled_at(run: str, path: Path) -> dt.datetime:
    try:
        return dt.datetime.strptime(run[:15], "%Y%m%dT%H%M%S")
    except ValueError:
        with guard.allowed():
            return dt.datetime.fromtimestamp(path.stat().st_mtime)


def _ranges(days: list[dt.date]) -> str:
    spans, first, last = [], days[0], days[0]
    for day in days[1:]:
        if day == last + dt.timedelta(days=1):
            last = day
        else:
            spans.append((first, last))
            first = last = day
    spans.append((first, last))
    return ", ".join(str(a) if a == b else f"{a}..{b}" for a, b in spans)

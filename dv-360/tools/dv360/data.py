"""Reading pulled data: the only way a script gets DV360 numbers.

    load("delivery_daily", periods.last_week())     one row per line item and day, for exactly that week
    load("reach_campaign_period", period)           a whole-period dataset: pulled for exactly that period
    latest("budgets")                               budgets, status and types as they are now: pulled today
    inventory()                                     what is pulled, by dataset and dates

load() gives every day once: where two pulls cover a day, the newer one is used. A day counts as pulled only when it
was over by then, or when the pull is from today. An empty cell is no number (NaN), never zero.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from pathlib import Path

from . import guard
from .datasets import BUDGETS, NO_LOSS_DATA, NUMBERS, datasets, definition
from .paths import advertiser, pulls_dir, today
from .periods import Period, as_period

FILE = re.compile(r"^(?P<advertiser>\d+)_(?P<start>[\d-]{10})_(?P<end>[\d-]{10})_(?P<at>\d{8}T\d{6})\.csv$")


class LoadError(Exception):
    """The data asked for isn't pulled, or can't answer: says why and what to fetch."""


@dataclass(frozen=True)
class Pull:
    dataset: str
    start: dt.date
    end: dt.date
    at: dt.datetime
    path: Path

    def has(self, day: dt.date) -> bool:
        return self.start <= day <= self.end and (day < self.at.date() or self.at.date() == today())


def pulls(dataset: str) -> list[Pull]:
    """This advertiser's pulls of one dataset, newest first."""
    folder, found = pulls_dir() / dataset, []
    with guard.allowed():
        paths = list(folder.glob("*.csv")) if folder.is_dir() else []
    for path in paths:
        match = FILE.match(path.name)
        if match and match["advertiser"] == advertiser():
            found.append(Pull(dataset, dt.date.fromisoformat(match["start"]), dt.date.fromisoformat(match["end"]),
                              dt.datetime.strptime(match["at"], "%Y%m%dT%H%M%S"), path))
    return sorted(found, key=lambda pull: pull.at, reverse=True)


def load(dataset: str, period):
    """The dataset's rows for exactly this period, as a pandas DataFrame."""
    period = as_period(period)
    _known(dataset)
    if dataset == BUDGETS:
        raise LoadError(f"{BUDGETS} is the advertiser as it is now, not a period: use latest({BUDGETS!r})")
    frame, used = _daily(dataset, period) if definition(dataset).daily else _whole(dataset, period)
    if dataset == "impression_loss_period" and frame.empty:
        raise LoadError(f"{NO_LOSS_DATA}.")
    _note(dataset, period, used, frame)
    return frame


def latest(dataset: str = BUDGETS):
    """The newest pull of the advertiser as it is now. It must have been pulled today."""
    _known(dataset)
    if dataset != BUDGETS:
        raise LoadError(f"{dataset} covers a period: use load({dataset!r}, period)")
    found = pulls(dataset)
    if not found or found[0].at.date() != today():
        raise LoadError(f"{dataset} is not pulled today: run fetch --query {dataset}, then this again")
    frame = read(found[0].path)
    _note(dataset, "now", found[:1], frame)
    return frame


def inventory():
    """What is pulled: one row per pull, newest first."""
    import pandas as pd

    return pd.DataFrame([{"dataset": pull.dataset, "start": pull.start, "end": pull.end, "pulled_at": pull.at}
                         for dataset in datasets() for pull in pulls(dataset)],
                        columns=["dataset", "start", "end", "pulled_at"])


def read(path: Path):
    """One pull. Ids, names and dates stay text; metrics become numbers."""
    import pandas as pd

    with guard.allowed():
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    return frame.assign(**{column: pd.to_numeric(frame[column]) for column in frame.columns if column in NUMBERS})


def _daily(dataset: str, period: Period):
    import pandas as pd

    found, chosen, missing = pulls(dataset), {}, []
    for day in period.days:
        pull = next((pull for pull in found if pull.has(day)), None)     # newest first: the newer pull wins
        if pull is None:
            missing.append(day)
        else:
            chosen.setdefault(pull, []).append(day.isoformat())
    if missing:
        raise LoadError(f"{dataset} is not pulled for {len(missing)} of these days: run fetch --query {dataset} "
                        f"--from {missing[0]} --to {missing[-1]}, then this again")
    parts = [(frame := read(pull.path))[frame["date"].isin(days)] for pull, days in chosen.items()]
    full = [part for part in parts if len(part)] or parts[:1]
    return pd.concat(full, ignore_index=True), list(chosen)


def _whole(dataset: str, period: Period):
    for pull in pulls(dataset):
        if (pull.start, pull.end) == (period.start, period.end) and pull.has(period.end):
            return read(pull.path), [pull]
    raise LoadError(f"{dataset} covers a whole period, so it needs a pull of exactly {period}: run fetch --query "
                    f"{dataset} --from {period.start} --to {period.end}, then this again")


def _known(dataset: str) -> None:
    if dataset not in datasets():
        raise LoadError(f"no dataset {dataset!r}; there are: {', '.join(datasets())}")


def _note(dataset: str, period, used: list[Pull], frame) -> None:
    from .output import note_load

    note_load(dataset, period, min(pull.at for pull in used), frame)

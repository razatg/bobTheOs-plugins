"""Hours with no ads. Google leaves them out of its file, so a stop shows only once they are put back in."""

from __future__ import annotations

from .paths import today
from .periods import as_period


def every_hour(frame, period):
    """youtube_hourly rows with one row for every line item, day and hour of the period: 0 where no ads ran.
    Today's hours after the last one Google has are left out: they are not known yet."""
    import pandas as pd

    metrics = ["impressions", "views", "spend"]
    keys = ["line_item_id", "date", "hour"]
    names = frame.groupby("line_item_id")["line_item"].last()
    grid = pd.MultiIndex.from_product([names.index, [str(day) for day in as_period(period).days], range(24)],
                                      names=keys)
    full = frame.groupby(keys)[metrics].sum().reindex(grid, fill_value=0).reset_index()
    full.insert(1, "line_item", full["line_item_id"].map(names))
    now = str(today())
    last = frame.loc[frame["date"] == now, "hour"].max()                 # NaN: nothing from today
    return full[(full["date"] != now) | (full["hour"] <= last)].reset_index(drop=True)

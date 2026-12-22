"""When in the day YouTube ads run, whether the daily budget runs out early, and what stopped. Clues, not DV360's own
loss reasons. Run: script --file youtube_hours.py (needs youtube_hourly for the last 14 days)."""

import pandas as pd

from dv360 import every_hour, load, output, periods, totals

period = periods.last_days(14)
KEYS = ["line_item_id", "line_item"]
hours = every_hour(load("youtube_hourly", period), period)
output(totals(hours, by="hour"), f"By hour of the day, {period}")
days = totals(hours, by=KEYS + ["date"])
output(days, "By day")

clues = []
for (identity, name), rows in hours.groupby(KEYS):
    ran = rows[rows["impressions"] > 0]
    if ran.empty:
        continue
    last = ran.iloc[-1]
    after = len(rows) - 1 - rows.index.get_loc(last.name)                # hours with no ads up to the period's end
    whole = rows[rows["date"] < last["date"]] if after else rows         # the day it stopped is not a normal day
    grid = whole.pivot(index="date", columns="hour", values="impressions")
    grid = grid[grid.sum(axis=1) > 0]
    midnight = grid[0].shift(-1)                                          # the next day's first hour
    nights = midnight.notna() & (grid[23] < midnight)
    peak = grid.sum().idxmax() if len(grid) else None
    spend = whole.groupby("date")["spend"].sum().loc[grid.index]
    clues.append({
        "line_item": name, "last_date": last["date"], "last_hour": last["hour"], "hours_without_ads_since": after,
        "peak_hour": peak, "days_seen": len(grid),
        "nights_seen": int(midnight.notna().sum()), "nights_it_restarted_at_midnight": int(nights.sum()),
        "daily_spend_min": spend.min(), "daily_spend_max": spend.max()})
output(pd.DataFrame(clues), "Clues: did it stop, and does the budget run out before midnight?", part=True)

"""Is a city or product behind its budget? Run: script --file pacing_by_name.py (needs delivery_daily
for the month so far and budgets pulled today)."""

from dv360 import add_ratios, named, output, pacing, periods

NAMES = ("Launch", "Always-on")          # what the person asked about, as they said it
period = periods.month_to_date()

budgets = named(pacing(period, "insertion_order"), *NAMES)
planned = budgets[budgets["expected"].notna()]
runs_now = (planned["status"] == "active") & (planned["budget_end"] >= str(period.end))
sums = planned[runs_now].groupby(["matched", "unit"], as_index=False)[["expected", "actual", "difference"]].sum()
output(add_ratios(sums), f"What runs now, against an even spend, {period}", part=True)
output(planned[runs_now], "Its insertion orders", part=True)
output(budgets.drop(planned[runs_now].index), "Paused, ended or without a budget: not counted above", part=True)

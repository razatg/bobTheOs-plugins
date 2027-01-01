"""This month's budgets against actual, by insertion order. Run: script --file budget_pacing.py (needs delivery_daily for
the month so far and budgets pulled today)."""

from dv360 import add_ratios, output, pacing, periods

period = periods.month_to_date()
budgets = pacing(period, "insertion_order")
planned = budgets[budgets["expected"].notna()]
summary = planned.assign(underspent_difference=planned["difference"].clip(upper=0),
                         overspent_difference=planned["difference"].clip(lower=0))
summary = summary.groupby("unit", as_index=False)[["expected", "actual", "difference", "underspent_difference",
                                                   "overspent_difference"]].sum()
output(add_ratios(summary), f"Budgets in total, {period}")
output(budgets, "By insertion order, furthest from its budget first")

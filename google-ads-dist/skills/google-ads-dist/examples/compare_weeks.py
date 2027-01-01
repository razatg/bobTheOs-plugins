"""Two calendar weeks, Monday to Sunday, by campaign (set the numbers). For the last 7 days against the 7 before, use
periods.last_days(7) and its .before() (references/methods.md, comparing periods). Run: script --file compare_weeks.py"""

from gads import load, output, periods, totals

WEEK, BEFORE = periods.last_week(), periods.week_before_last()   # or periods.iso_week(49), periods.iso_week(48)

now = totals(load("campaign_daily", WEEK), by="campaign_name")
then = totals(load("campaign_daily", BEFORE), by="campaign_name")
table = now.merge(then, on="campaign_name", how="outer", suffixes=("", "_before")).fillna(0)
table["cpa_change_percent"] = (table["cpa"] / table["cpa_before"] - 1) * 100
table = table.sort_values("cost", ascending=False)
output(table[["campaign_name", "cost", "cost_before", "goal_conversions", "goal_conversions_before", "cpa",
              "cpa_before", "cpa_change_percent"]], f"Campaigns, {WEEK} against {BEFORE}")

"""This month so far against the same days of last month, by campaign. Run: script --file compare_months.py"""

from gads import load, output, periods, totals

NOW, THEN = periods.month_to_date(), periods.same_days_last_month()   # or periods.month(2026, 11), ...

now = totals(load("campaign_daily", NOW), by="campaign_name")
then = totals(load("campaign_daily", THEN), by="campaign_name")
table = now.merge(then, on="campaign_name", how="outer", suffixes=("", "_before")).fillna(0)
output(table[["campaign_name", "cost", "cost_before", "installs", "installs_before", "goal_conversions",
              "goal_conversions_before", "cpa", "cpa_before"]].sort_values("cost", ascending=False),
       f"Campaigns, {NOW} against {THEN}")

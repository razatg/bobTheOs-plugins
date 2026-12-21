"""Bid and budget recommendations by the decision method (references/bid-budget-algorithm.md): the last 7 days
against the two weeks before, with today's bids and budgets. Run: script --file bid_recommendations.py (needs
campaign_daily for 21 days and bid_budget_inputs pulled today). Show the table, agree the changes with the person,
then save them with bid-budget-propose."""

from gads import account, latest, load, output, periods, totals

w0 = periods.last_days(7)
w1 = w0.before()
w2 = w1.before()
STEP = float(account.settings().get("bid_budget_change_pct") or 10) / 100


def week(period, name):
    table = totals(load("campaign_daily", period), by=["campaign_id", "campaign_name"])
    return table[["campaign_id", "campaign_name", "cost", "installs", "impressions", "cpi", "cpm"]].rename(
        columns=lambda c: c if c.startswith("campaign") else f"{c}_{name}")


trend = week(w0, "w0").merge(week(w1, "w1").drop(columns="campaign_name"), on="campaign_id", how="left")
trend = trend.merge(week(w2, "w2").drop(columns="campaign_name"), on="campaign_id", how="left")
now = latest("bid_budget_inputs")[["campaign_id", "target_cpa", "daily_budget"]]
table = trend.merge(now, on="campaign_id", how="left")
reference_cpi = (table["cpi_w1"] + table["cpi_w2"]) / 2
reference_cpm = (table["cpm_w1"] + table["cpm_w2"]) / 2
better = table["cpi_w0"] < reference_cpi
cheaper = table["cpm_w0"] <= reference_cpm * 1.05
constrained = table["cost_w0"] >= table["daily_budget"] * 7 * 0.9
table["action"] = "hold"
table.loc[better & cheaper, "action"] = "raise bid"
table.loc[~better & ~cheaper, "action"] = "lower bid"
sign = table["action"].map({"raise bid": 1, "lower bid": -1, "hold": 0})
table["new_target_cpa"] = (table["target_cpa"] * (1 + sign * STEP)).round(2)
table["new_daily_budget"] = (table["daily_budget"] * (1 + sign * STEP * constrained)).round(2)
table.loc[table["installs_w0"] < 10, "action"] += " (under 10 installs: weak evidence)"
output(table[["campaign_id", "campaign_name", "cost_w0", "installs_w0", "impressions_w0", "cpi_w0", "cpm_w0", "target_cpa",
              "new_target_cpa", "daily_budget", "new_daily_budget", "action"]],
       f"Bid and budget recommendations, {w0} against the two weeks before")

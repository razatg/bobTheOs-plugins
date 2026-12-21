"""Last week against the week before: the account, its networks, the campaigns that moved most, and what was
changed. Run: script --file weekly_brief.py (needs campaign_daily, network_daily and change_history pulled)."""

from gads import add_ratios, load, output, periods, totals

now, before = periods.last_week(), periods.week_before_last()
KEEP = ["cost", "impressions", "clicks", "installs", "goal_conversions"]


def side_by_side(dataset, by):
    current = totals(load(dataset, now), by=by)
    previous = totals(load(dataset, before), by=by)
    keys = [by] if by else []
    if not by:
        both = current[KEEP].join(previous[KEEP].add_suffix("_before"))
    else:
        both = current[keys + KEEP].merge(previous[keys + KEEP].rename(columns={c: f"{c}_before" for c in KEEP}),
                                          on=keys, how="outer").fillna(0)
    both = add_ratios(add_ratios(both), suffix="_before")
    both["goal_change"] = both["goal_conversions"] - both["goal_conversions_before"]
    return both


output(side_by_side("campaign_daily", None), f"Account, {now} against {before}")
output(side_by_side("network_daily", "network"), "By network")
campaigns = side_by_side("campaign_daily", "campaign_name")
movers = campaigns.reindex(campaigns["goal_change"].abs().sort_values(ascending=False).index).head(10)
output(movers, "Campaigns that moved most", part=True)
changes = load("change_history", now)
output(changes[["changed_at", "user_email", "change_resource_type", "operation", "campaign_id", "changed_fields"]],
       "What was changed last week")

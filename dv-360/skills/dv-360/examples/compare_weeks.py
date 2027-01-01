"""Last week against the week before, by campaign, with what moved spend (references/methods.md, what moved spend).
Run: script --file compare_weeks.py (needs delivery_daily)."""

from dv360 import add_ratios, load, output, periods, totals

now, before = periods.last_week(), periods.week_before_last()
SUMS = ["impressions", "clicks", "spend", "conversions"]


def side_by_side(a, b, keys):
    a, b = (totals(frame, by=keys)[keys + SUMS] for frame in (a, b))
    both = a.merge(b, on=keys, how="outer", suffixes=("", "_before")).fillna(dict.fromkeys(
        SUMS + [f"{name}_before" for name in SUMS], 0))
    both = add_ratios(add_ratios(both), suffix="_before")
    both["spend_change"] = both["spend"] - both["spend_before"]
    # What moved spend: more or fewer impressions at the old CPM, then the change of CPM on today's impressions.
    old_cpm = both["cpm_before"].fillna(both["cpm"])
    both["spend_change_from_volume"] = (both["impressions"] - both["impressions_before"]) * old_cpm / 1000
    both["spend_change_from_cpm"] = both["spend_change"] - both["spend_change_from_volume"]
    return both


current, previous = load("delivery_daily", now), load("delivery_daily", before)
output(side_by_side(current, previous, ["currency"]), f"Advertiser, {now} against {before}")
campaigns = side_by_side(current, previous, ["campaign_id", "campaign"])
campaigns = campaigns.reindex(campaigns["spend_change"].abs().sort_values(ascending=False).index)
output(campaigns, "Campaigns, most moved first")

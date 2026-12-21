"""LOW-labelled assets that do worse than their campaign: act on two or more weak metrics, watch one.
Run: script --file poor_creatives.py (needs creative_asset_daily for the account's creative lookback)."""

from gads import account, divide, load, output, periods

settings = account.settings()
period = periods.last_days(int(settings.get("creative_lookback_days") or 15))
MIN_IMPRESSIONS = float(settings.get("creative_min_impressions") or 50000)
SUMS = ["impressions", "clicks", "cost", "installs"]

rows = load("creative_asset_daily", period).sort_values("date")
keys = ["campaign_name", "ad_group_name", "asset_id", "asset_name", "asset_type", "field_type"]
assets = rows.groupby(keys, as_index=False).agg(**{c: (c, "sum") for c in SUMS},
                                                performance_label=("performance_label", "last"))
campaign = rows.groupby("campaign_name", as_index=False)[SUMS].sum()
campaign = campaign.assign(campaign_ctr=divide(campaign["clicks"], campaign["impressions"]),
                           campaign_cti=divide(campaign["installs"], campaign["clicks"]),
                           campaign_cpc=divide(campaign["cost"], campaign["clicks"]))
assets = assets.merge(campaign[["campaign_name", "campaign_ctr", "campaign_cti", "campaign_cpc"]], on="campaign_name")
assets = assets.assign(ctr=divide(assets["clicks"], assets["impressions"]),
                       cti=divide(assets["installs"], assets["clicks"]),
                       cpc=divide(assets["cost"], assets["clicks"]))
weak = ((assets["ctr"] < 0.9 * assets["campaign_ctr"]).astype(int) + (assets["cti"] < 0.9 * assets["campaign_cti"])
        + (assets["cpc"] > 1.1 * assets["campaign_cpc"]))
low = assets[(assets["performance_label"] == "LOW") & (assets["impressions"] >= MIN_IMPRESSIONS) & (weak >= 1)]
low = low.assign(verdict=weak[low.index].map(lambda n: "act: pause or replace" if n >= 2 else "watch a week"))
output(low[keys + SUMS + ["ctr", "cti", "cpc", "verdict"]].sort_values("cost", ascending=False),
       f"LOW assets doing worse than their campaign, {period}", part=True)

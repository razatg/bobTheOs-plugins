"""One way to find text to change: live LOW headlines and descriptions with enough impressions, with their ad group's
BEST and GOOD text of the same kind. Needs creative_text_inventory pulled today and creative_asset_daily for the
account's creative lookback.
Run: script --file copy_candidates.py. Then agree the edits with the person and save them as a CSV of ad_id,
field_type, old_text, new_text, rationale (one row per ad) for ad-text-propose --changes."""

from gads import account, add_ratios, latest, load, output, periods

settings = account.settings()
period = periods.last_days(int(settings.get("creative_lookback_days") or 15))
MIN_IMPRESSIONS = float(settings.get("creative_min_impressions") or 50000)
SUMS = ["impressions", "clicks", "cost", "installs"]
KEYS = ["ad_group_id", "asset_id", "field_type"]

live = latest("creative_text_inventory")
daily = load("creative_asset_daily", period)
spend = daily[daily["asset_type"] == "TEXT"].groupby(KEYS, as_index=False)[SUMS].sum()

ranked = live[live["performance_label"].isin(["BEST", "GOOD"])].sort_values("performance_label")   # BEST first
examples = (ranked.drop_duplicates(["ad_group_id", "field_type", "asset_text"])
            .groupby(["ad_group_id", "field_type"])["asset_text"].agg(lambda texts: " / ".join(texts[:5]))
            .rename("best_and_good_text").reset_index())

low = live[live["performance_label"] == "LOW"]
assets = (low.groupby(["campaign_name", "ad_group_name", *KEYS, "asset_text"], as_index=False)["ad_id"]
          .agg(lambda ads: ",".join(sorted(set(ads)))).rename(columns={"ad_id": "ad_ids"}))
assets = assets.merge(spend, on=KEYS).merge(examples, on=["ad_group_id", "field_type"], how="left")
assets = add_ratios(assets[assets["impressions"] >= MIN_IMPRESSIONS].sort_values("cost", ascending=False))
output(assets[["campaign_name", "ad_group_name", "field_type", "asset_id", "ad_ids", "asset_text", *SUMS,
               "ctr_percent", "cti_percent", "best_and_good_text"]],
       f"LOW text with at least {MIN_IMPRESSIONS:,.0f} impressions, {period}", part=True)

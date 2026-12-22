---
name: google-ads-dist
description: Use for any Google Ads app-campaign question - how the account, a network, a campaign group or a creative is doing, period comparisons, why a number moved, what was changed, and changes to bids, budgets, ad text and ad images. You pull the data and answer by writing a short Python script on it with the plugin's gads library.
---

# Google Ads: pull, write a script, answer

1. **What is pulled.** A two-line script: `from gads import inventory, output` then `output(inventory(), "Pulled")`.
2. **Pull what's missing** with `fetch`. Most questions: `fetch --all`. Otherwise `fetch --query <dataset> --from
   <day> --to <day>`. A missing day makes `load` stop and say what to fetch, so you can also just try.
3. **Write a script** for the question, save it as a `.py` file in this conversation, and run `script --file <it>`.
   Start from an example below when one is close.
4. **Answer from the tables it shows.** They passed the checks; numbers you print yourself didn't, so put every
   number the answer uses in a table handed to `output`.

## The library

```python
from gads import load, latest, totals, cpa, add_ratios, divide, named, periods, account, output

week = load("campaign_daily", periods.last_week())      # a DataFrame, every day once, cost in currency
by_campaign = totals(week, by="campaign_name")          # sums, then cpa, cpi, cpc, cpm, ctr_percent, cti_percent,
                                                        # conversion_rate_percent from those sums
output(by_campaign, "Last week by campaign")            # a whole breakdown: its totals must equal the data's
output(by_campaign.head(5), "Top 5", part=True)         # a part (filtered, top N): must not exceed them
```

- **Periods:** `periods.last_week()`, `week_before_last()`, `iso_week(50)`, `yesterday()`, `same_day_last_week()`,
  `last_days(7)`, `month_to_date()`, `same_days_last_month()`, `month(2026, 11)`, `last_month()`,
  `between("2026-12-01", "2026-12-07")`; `p.before()` is the same length just before.
- **goal_conversions** is the account's primary goal (`account.primary_goal()`: in-app conversions or installs);
  CPA divides by it. `account.settings()` has the account's limits and creative thresholds.
- **Comparisons:** merge two `totals` tables with `suffixes=("", "_before")`; `add_ratios(table, suffix="_before")`
  works a suffixed set out. Name changes `..._change` or `..._change_percent`.
- **Ratios only from totals.** Never average a ratio over days or rows: the check recomputes every ratio column from
  its own row's totals and refuses a wrong one.
- **A name the person says** (a city, a campaign group): `named(table, "Mumbai", "Kochi")` keeps the rows with it
  anywhere in a campaign, ad group or asset name, and adds `matched` to group by. Don't write your own name search:
  names are joined by underscores, where a whole-word one finds nothing. It lists what it matched: read that, and leave
  out what isn't meant.
- **Finding nothing is about the search**, never "no spend" or "no such campaign". Try another spelling or look at the
  whole table first.
- **A follow-up with other dates or names:** run the script again for them. Don't repeat a number or a "not found" from
  an earlier answer.
- **Read data only with `load`, `latest` and `inventory`.** Opening the pulled files yourself is refused.
- If the checks fail nothing is shown: read the reason, fix the script, run it again.

## Datasets

Daily ones (`*_daily`) load for any days pulled. Whole-period ones (`*_period`) sum a period inside Google, so they
need a pull of exactly the period you load. `bid_budget_inputs`, `creative_text_inventory` and
`creative_image_inventory` are the account as it is now: `latest(name)`, pulled today. `change_history` loads for a period pulled after the period ended.

| Dataset | Rows | Columns besides ids and names |
|---|---|---|
| campaign_daily | campaign x day | campaign_status, campaign_sub_type, impressions, clicks, cost, conversions, all_conversions, installs, in_app_conversions |
| network_daily | campaign x network x day | the same metrics, network (SEARCH, YOUTUBE, CONTENT, ...) |
| conversion_action_daily | campaign x conversion action x day | conversion_action_name, conversion_action_category, conversions, all_conversions, installs, in_app_conversions |
| campaign_reach_daily | campaign x day | unique_users, frequency (these don't add up across days) |
| creative_asset_daily | asset x ad group x day | asset_type, field_type, performance_label, the campaign metrics |
| creative_conversion_action_daily | asset x conversion action x day | conversion_action_name, conversions, installs, in_app_conversions |
| account_network_period | network | impressions, clicks, cost, installs, in_app_conversions |
| campaign_network_period | campaign x network | the same |
| campaign_primary_conversion_period | campaign x network | impressions, clicks, cost, primary_conversions |
| adgroup_primary_conversion_period | ad group x network | the same |
| campaign_reach_period | campaign | reach, and the period's metrics |
| creative_period, creative_headline_period, creative_description_period, creative_image_period, creative_video_period | asset | asset_text or image_url or video_id, performance_label, impressions, clicks, cost, installs, in_app_conversions |
| creative_text_inventory | text asset x ad, now | ad_id, ad_status, asset_text, field_type (HEADLINE, DESCRIPTION), performance_label |
| creative_image_inventory | image asset x ad, now | ad_id, ad_status, image_url, image_width, image_height, mime_type |
| bid_budget_inputs | campaign, now | target_cpa, daily_budget, campaign_budget_id, bidding_strategy_type, status, and the last pull's metrics |
| change_history | change | changed_at, user_email, change_resource_type, operation, campaign_id, changed_fields |

Cost, impressions, clicks, installs and conversions add up; reach, users and frequency don't. Conversions arrive
late: say when the last days aren't mature.

## Examples (in `examples/` beside this file, each checked by the plugin's tests)

- `weekly_brief.py`: last week against the week before - account, networks, top movers, changes made.
- `compare_weeks.py`, `compare_months.py`: two weeks or two month-spans by campaign.
- `bid_recommendations.py`: the bid and budget method on three weeks and today's bids.
- `poor_creatives.py`: LOW assets doing worse than their campaign.
- `copy_candidates.py`: one way to find text to change - LOW text, with its ad group's BEST and GOOD text.

How to read the numbers (what is a real change, the order to look for why, creatives): `references/methods.md`. The
bid and budget method: `references/bid-budget-algorithm.md`.

## Changing bids and budgets

Agree the changes with the person, then `bid-budget-propose --changes <a CSV or JSON: campaign_id, target_cpa and/or
daily_budget, rationale>`. A script can save that CSV beside itself. It saves a proposal; it goes live only after the
person approves it, with `bid-budget-apply` through `bob_make_live`. Live values are checked again then.

## Changing ad text

`ad-text-propose --changes <a CSV or JSON>` takes any edits to app ads' headlines and descriptions. Each row:
`ad_id, field_type (HEADLINE or DESCRIPTION), old_text, new_text, rationale`. Empty old_text adds new_text; empty
new_text takes old_text out; both replace. Which ads and what words are yours and the person's to decide;
`copy_candidates.py` is one way to start.

- It needs `creative_text_inventory` pulled today (`fetch --query creative_text_inventory`): the text each ad has.
- It checks only Google's rules and the account's: headlines 1-30 characters, descriptions 1-90, 1 to 5 of each per
  ad and none twice in one ad; a protected name in the old text stays in the new; excluded campaigns aren't touched.
  One failing edit saves nothing: fix what it names and run it again.
- Agree the edits with the person first. It goes live only after they approve it, with `ad-text-apply` through
  `bob_make_live`; the live ads are checked again then.

## Changing ad images

1. `fetch --query creative_image_inventory`: each ad's images today, with their size and address.
2. Choose images with a script (for example from `creative_image_period`), or take the person's choice.
3. `image-set --assets <asset ids>` downloads them as an image set. A plugin that makes images (Creative Studio's
   `create-image --image-set <the file>`) works from it; its outputs keep the asset ids they were made from.
4. `ad-images-propose --images <the creative it made>`: each ready image replaces the image it was made from, in every
   ad that has it today. For other edits add `--changes` (`ad_id, old_asset_id, new_image, rationale`; empty
   old_asset_id adds, empty new_image takes out). Checks: PNG or JPEG up to 5 MB, at most 20 images per ad, none twice,
   excluded campaigns. Google checks the image's shape when it is uploaded.
5. It goes live only after the person approves it, with `ad-images-apply` through `bob_make_live`.

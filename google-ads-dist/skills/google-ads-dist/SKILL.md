---
name: google-ads-dist
description: Use for any Google Ads app-campaign question - how the account, a network, a campaign group or a creative is doing, period comparisons, why a number moved, what was changed; changes to bids, budgets and ads (text, images, videos); new campaigns and ad groups, and their status, targeting and conversion goals. You pull the data and answer by writing a short Python script on it with the plugin's gads library.
---

# Google Ads: pull, write a script, answer

1. **What is pulled.** A two-line script: `from gads import inventory, output` then `output(inventory(), "Pulled")`.
2. **Pull only what the question needs** with `fetch`. First decide what that is: which entities, which period,
   which filters, and the method for it in `references/` (it says what it needs). Then a ready-made dataset
   (`fetch --query <dataset>`) or your own query, so Google filters it (below: `fetch --gaql <name>.sql --from <day>
   --to <day>`). `fetch --all` pulls every performance dataset: only when the question really needs them all. A
   missing day makes `load` stop and say what to fetch.
3. **Write a script** for the question, save it as a `.py` file in this conversation, and run `script --file <it>`.
   The examples below show how to call the library; the methods are in `references/`.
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
need a pull of exactly the period you load. `bid_budget_inputs`, `campaign_setup`, `campaign_targeting`,
`ad_group_inventory` and the `creative_*_inventory` ones are the account as it is now: `latest(name)`, pulled today and
after the last change made live (fetch pulls them again then). `change_history` loads for a period pulled after the period ended.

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
| creative_video_inventory | video asset x ad, now | ad_id, ad_status, youtube_video_id, youtube_video_title |
| campaign_setup | campaign, now | campaign_status, subtype, app_id, app_store, goal, target_cpa, target_roas, daily_budget, start_date_time, end_date_time, conversion_actions (ids joined by \|) |
| campaign_targeting | location or language x campaign, now | criterion_type, negative, geo_target_constant, language_constant |
| ad_group_inventory | ad group, now (paused ones too) | campaign_status, ad_group_status |
| bid_budget_inputs | campaign, now | target_cpa, daily_budget, campaign_budget_id, bidding_strategy_type, status, and the last pull's metrics |
| change_history | change | changed_at, user_email, change_resource_type, operation, campaign_id, changed_fields |

Cost, impressions, clicks, installs and conversions add up; reach, users and frequency don't. Conversions arrive
late: say when the last days aren't mature.

## Your own query (`fetch --gaql`)

A Google Ads query in a `.sql` file you write here; its name becomes the dataset's (`low_text.sql` → `load("low_text",
period)`). Filter in the query (a label, a minimum of impressions), so only what the question needs comes back:

```sql
SELECT ad_group_ad.ad.id AS ad_id, campaign.name AS campaign_name, ad_group.name AS ad_group_name,
  asset.text_asset.text AS asset_text, ad_group_ad_asset_view.field_type AS field_type,
  metrics.impressions AS impressions, metrics.clicks AS clicks, metrics.cost_micros / 1000000 AS cost,
  metrics.biddable_app_install_conversions AS installs
FROM ad_group_ad_asset_view
WHERE ad_group_ad_asset_view.performance_label = "LOW" AND metrics.impressions > 10000
  AND segments.date BETWEEN "{start_date}" AND "{end_date}"
```

It runs only if it is one SELECT from a resource the plugin's own queries read (`tools/gads/queries/` shows them, and
the fields that work), names every column with AS the way the library does (cost in currency, installs), and takes
its dates as above. Selecting `segments.date` gives a row per day: the name then ends in `_daily`. Fetch adds a limit
of 100,000 rows; past it nothing is kept and you ask for less.

## Methods and examples

The account's methods are in `references/`: follow them, or propose a better one out loud (they say how).

- `references/methods.md`: what is a real change, comparing periods, why a number moved, which creatives to change
  and how to write new text.
- `references/bid-budget-algorithm.md`: the bid and budget method.

Examples (in `examples/` beside this file, each checked by the plugin's tests) show how to call the library:
`compare_weeks.py`, `compare_months.py` (two periods by campaign), and `bid_recommendations.py`, the whole bid and
budget method as code, which runs as it is (`script --file bid_recommendations.py`).

## Changing bids and budgets

Agree the changes with the person, then `bid-budget-propose --changes <a CSV or JSON: campaign_id, target_cpa and/or
daily_budget, rationale>`. `output()` saves each table a script shows as a CSV and prints its path: pass that path. It saves a proposal; it goes live only after the
person approves it, with `bid-budget-apply` through `bob_make_live`. Live values are checked again then.

## What the person gives, in any form

People give changes loosely: a spreadsheet in any layout, images in every size or one master, YouTube links, a
description ("festive, mention the offer"). You turn it into the command's input; the commands never see the raw form.

- **Read a spreadsheet with a script.** When a column is unclear (is "Copy 1" a headline or a description?), ask.
- **Text the person didn't give:** write it from what they described and the text the campaign's ad groups have now
  (`creative_text_inventory`), and show the drafts in the chat before proposing.
- **Images:** use the sizes given as they are. An app ad takes landscape (1.91:1), square (1:1) and portrait (4:5);
  for a shape that is missing, send the master to Creative Studio (an image set, then its `create-image`) for just
  that shape. Pass every file with `--images` (a creative, an image set or an image file; repeat it), or give an https
  link or `asset:<id>`.
- **Videos** are YouTube links (public or unlisted) or `asset:<id>`. Nothing is uploaded.
- **Say where each new line, image and video came from** with `source`: `given` (by the person), `written` (by you) or
  `made` (by a plugin from what the person gave). The proposal shows it, so the person checks what you wrote.
- Ask rather than guess what "top 20", "these campaigns" or "the theme" means, and list what you chose.

## Changing ads

`ads-propose --changes <a CSV or JSON> [--images <file>]...` takes any edits to app ads. Each row: `ad_id, field
(HEADLINE, DESCRIPTION, IMAGE or VIDEO), old, new, source, rationale`. Empty old adds new; empty new takes old out;
both replace. For an image or video, old is its asset id in the ad. Which ads and what goes in them are yours and the
person's to decide (`references/methods.md` has the method for text). Never retype ids or old text: have the script that
found the ads output the edits as a table with these columns (ad_id from the pull, old from its text; other columns
are ignored), and pass the CSV it saved to `--changes`. The new text is yours, not the script's: write each line by
the copy method in `references/methods.md`, into a small file keyed by asset id that the script joins in. Never
generate copy with rules or templates in code.

- It needs today's pull of what the edits touch: `creative_text_inventory` for headlines and descriptions,
  `creative_image_inventory` for images, `creative_video_inventory` for videos. If any is missing it names them all.
- Only the parts an edit touches are sent: a description edit leaves the ad's headlines, images and videos as they are.
- It checks Google's rules and the account's (headlines 1-30 characters, descriptions 1-90, 1 to 5 of each, up to 20
  images and 20 videos, none twice; PNG or JPEG up to 5 MB; protected names kept; excluded campaigns left alone), then
  Google checks the whole thing without changing anything. One problem saves nothing: fix it and run it again.
- To redo images from the ads' own: `image-set --assets <ids>`, Creative Studio's `create-image --image-set <it>`, then
  `ads-propose --images <the creative it made>` with no `--changes` puts each new image where it was made from.
- It goes live after the person approves it, with `ads-apply` through `bob_make_live`. New images and videos are made
  once, then each ad is updated; an ad that changed since is held with its reason and the rest go ahead.

## Creating and changing campaigns and ad groups

`campaign-propose --plan <a JSON file or JSON> [--images <file>]...` takes new app campaigns, new ad groups in campaigns
the account has, and changes to either. Pull `campaign_setup` today first, and `ad_group_inventory` too when the plan
adds or changes an ad group. A campaign or ad
group is named by its id or its exact name.

```json
{"ad_groups": [{"campaign": "Bike - Pune - Installs", "name": "Christmas", "status": "PAUSED",
                "ad": {"source": "written", "headlines": ["Christmas rides for less", "..."],
                       "descriptions": [{"text": "...", "source": "given"}],
                       "images": [{"image": "xmas-landscape.png", "source": "given"}, "asset:123"],
                       "videos": [{"video": "https://youtu.be/...", "source": "given"}]}}],
 "campaigns": [{"name": "Bike - Nashik - Installs", "type": "installs", "app_id": "...", "app_store": "google",
                "goal": "OPTIMIZE_INSTALLS_TARGET_INSTALL_COST", "target_cpa": 35, "daily_budget": 2500,
                "locations": ["Nashik"], "languages": ["en"], "conversion_actions": ["123"], "start": "2026-12-24",
                "end": "", "status": "PAUSED", "ad_groups": [...]}],
 "changes": [{"ad_group": "Christmas", "campaign": "Bike - Pune - Installs", "status": "PAUSED"},
             {"campaign": "Bike - Pune - Installs", "end": "2027-01-02",
              "locations": {"add": ["Nashik"], "remove": ["1007768"]}, "conversion_actions": ["123"]}]}
```

- **A campaign like another:** copy its settings from `campaign_setup` and `campaign_targeting` (ids work as they
  are) and change what the person asked.
- `goal` is one of Google's app goals: `OPTIMIZE_INSTALLS_TARGET_INSTALL_COST`, `OPTIMIZE_IN_APP_CONVERSIONS_TARGET_
  INSTALL_COST`, `OPTIMIZE_IN_APP_CONVERSIONS_TARGET_CONVERSION_COST` (these need `target_cpa`),
  `OPTIMIZE_RETURN_ON_ADVERTISING_SPEND` (`target_roas`), or the `..._WITHOUT_...` ones (no target).
- Places and languages can be names: Google looks them up, and a name that is more than one place stops with the
  choices, to give as an id. A change takes the ad group's campaign for locations, languages and end dates.
- New campaigns and ad groups start PAUSED unless the plan says ENABLED. Ad groups have no end date: after a seasonal
  ad group, propose pausing it, and say so when you propose it.
- **A theme over many campaigns:** for a time-limited theme, a new ad group beside the current one (paused at the end,
  the old one back on) keeps both its results and the way back clean; editing the ads in place (`ads-propose`) suits a
  lasting change. Ask the person which they mean when it isn't clear.
- It checks names (no second campaign or ad group of the same name), the account's excluded campaigns and each ad's
  text and media, then Google checks the whole plan. The page shows the new daily spend and what starts on.
- It goes live after the person approves it, with `campaign-apply` through `bob_make_live`: one campaign at a time,
  all of it or none. A retry takes what is already there as made.
- Every apply step sends changes a batch at a time and sends again, after a short wait, what Google refuses with
  "try again" (another change to the same thing at that moment, or a passing fault). What it still refuses is marked
  failed, so approving the same proposal again sends only that.


---
name: dv-360
description: "Use for any question about Display & Video 360 (DV360, DBM, programmatic display and video, YouTube bought through DV360): impressions, clicks, CTR, spend, CPM and conversions over a period or against another one, budget against actual spend and pacing, underspend or overspend, when in the day ads run or stop, why impressions were lost, unique reach and frequency, by campaign, insertion order (IO) or line item. You pull the data and answer by writing a short Python script on it with the plugin's dv360 library. Read-only."
---

# Display & Video 360: pull, write a script, answer

1. **Pull only what the question needs** with `fetch`. First decide what that is: which entities, which period, and
   the method for it in `references/methods.md`. Then `fetch --query <dataset> --from <day> --to <day>`, or define
   your own report (below) when no dataset is cut the way the question needs. `fetch --all` pulls every dataset: only
   when the question really needs them all. Missing data makes `load` stop and say what to fetch.
2. **Write a script** for the question, save it as a `.py` file in this conversation, and run `script --file <it>`.
   The examples below show how to call the library and run as they are (`script --file budget_pacing.py`); the
   methods are in `references/methods.md`.
3. **Answer from the tables it shows.** They passed the checks; numbers you print yourself didn't, so put every number
   the answer uses in a table handed to `output`. Say the dates covered; if the person gave none, use last week.

A report can take several minutes. If `fetch` says Google is still making it, run the same `fetch` again: it picks up the
same report.

## The library

```python
from dv360 import load, latest, inventory, totals, add_ratios, divide, named, pacing, every_hour, periods, output

week = load("delivery_daily", periods.last_week())      # a DataFrame, every day once
by_campaign = totals(week, by=["campaign_id", "campaign"])   # sums, then ctr_percent, cpm, cpc, cost_per_conversion
output(by_campaign, "Last week by campaign")            # a whole breakdown: its totals must equal the data's
output(by_campaign.head(5), "Top 5", part=True)         # a part (filtered, top N): must not exceed them
output(pacing(periods.month_to_date()), "Budgets")      # expected against actual, per insertion order
```

- **Periods:** `periods.last_week()`, `week_before_last()`, `iso_week(50)`, `yesterday()`, `same_day_last_week()`,
  `last_days(7)`, `month_to_date()`, `same_days_last_month()`, `month(2026, 11)`, `last_month()`,
  `between("2026-12-01", "2026-12-07")`; `p.before()` is the same length just before.
- **Comparisons:** merge two `totals` tables with `suffixes=("", "_before")`; `add_ratios(table, suffix="_before")`
  works out a suffixed set. Name changes `..._change` or `..._change_percent`.
- **Names repeat:** group by the id and the name together.
- **A name the person says** (a city, a product): `named(table, "Mumbai", "Kochi")` keeps the rows with it anywhere
  in a campaign, insertion order or line item name, and adds `matched` to group by. Don't write your own name search:
  names are joined by underscores, where a whole-word one finds nothing. It lists what it matched: read that, and leave
  out what isn't meant.
- **Finding nothing is about the search**, never "no budget" or "no spend". Try another spelling or look at the whole
  table first.
- **A follow-up with other dates or names:** run the script again for them. Don't repeat a number or a "not found" from
  an earlier answer.
- **`pacing(period, level)`**: level is `campaign`, `insertion_order` or `line_item`. Needs `delivery_daily` for the
  period and `budgets` from today. For one city or product: `named(pacing(period), "Mumbai")`.
- **`every_hour(frame, period)`** puts the hours with no ads back into `youtube_hourly`, as 0. Use it before you look for
  a stop.
- **Read data only with `load`, `latest` and `inventory`.** Opening the pulled files yourself is refused.
- If the checks fail nothing is shown: read the reason, fix the script, run it again.

## Datasets

| Dataset | Rows | Columns besides ids and names |
|---|---|---|
| delivery_daily | line item x day | currency, impressions, clicks, spend, conversions |
| youtube_hourly | YouTube line item x day x hour with ads (at most 31 days) | hour (0-23, the advertiser's time zone), currency, impressions, views, spend |
| budgets | budget, now: `latest("budgets")` | level (insertion_order, line_item), line_item_type, status, pacing_type, unit, budget, budget_start, budget_end, note |
| impression_loss_period | insertion order x reason | reason, lost |
| reach_campaign_period, reach_insertion_order_period, reach_line_item_period | entity (at most 92 days) | reach, frequency |

A `_period` dataset needs a pull of exactly the period you load. An empty cell is no number, not zero. **Spend** is
DV360's "Revenue (Advertiser Currency)", not media cost: say the currency.

Pull `youtube_hourly` only for a question about the time of day or delivery stopping: up to 24 times the rows. It has no
campaign: match `line_item_id` to `delivery_daily` for that.

## Why are we losing impressions

1. `budgets` says each line item's `line_item_type`.
2. **Real-time bidding line items:** pull `impression_loss_period`. Shares are of the losses reported, not of all
   available impressions, and don't turn into lost money.
3. **`youtube_and_partners...` line items:** Google does not give their loss reasons in reports. Say so, and point to the
   DV360 screen (the insertion order's Impressions lost chart, then Explore). Beside that, give the clues the data holds
   (`examples/youtube_hours.py`, `references/methods.md`), and call them clues.

## Your own report (`fetch --report`)

A `.json` file you write here; its name becomes the dataset's (`io_daily.json` → `load("io_daily", period)`):

```json
{"type": "STANDARD", "dimensions": ["date", "insertion_order_id", "insertion_order", "currency"],
 "metrics": ["impressions", "clicks", "spend"]}
```

Dimensions: date, hour, campaign_id, campaign, insertion_order_id, insertion_order, line_item_id, line_item, currency,
reason. Metrics: impressions, clicks, spend, conversions, views, reach, frequency, lost. Type: STANDARD, YOUTUBE (views,
hours), REACH (reach, frequency) or INVENTORY_AVAILABILITY. A report with spend has currency; one with date is named
`..._daily`. `fetch --query <name>` pulls it again for other dates.

## Examples (in `examples/` beside this file, each checked by the plugin's tests; run as they are or adapt; each follows a method in `references/methods.md`)

- `compare_weeks.py`: last week against the week before, by campaign, with what moved spend.
- `budget_pacing.py`: this month's budgets against actual, and what is most behind or ahead.
- `pacing_by_name.py`: is Mumbai behind its budget? What runs now, apart from paused and ended budgets.
- `youtube_hours.py`: when in the day YouTube ads run, whether the budget runs out early, and what stopped.
- `impression_loss.py`: lost impressions by reason, for real-time bidding line items.

How to read what moved spend, pacing, hours and reach: `references/methods.md`. Follow it, or propose a better way
out loud (it says how).

---
name: meta-ads
description: "Use for questions about Meta (Facebook and Instagram) ads: which ad accounts Bob can see, campaign, ad set and ad performance (spend, impressions, clicks, CTR, CPM, CPA, ROAS, results) by date range and breakdown, trends, anomalies, benchmarks, opportunity score, creatives, previews, audiences and the history of what was changed; and to change them: budgets, bids, names, turning on or pausing, new campaigns, ad sets, ads, creatives and custom audiences."
---

# Meta Ads

Works through Meta's own Ads MCP server (`mcp.facebook.com/ads`) with the client's system-user token. Run every
command with the `bob_plugin_run` tool, plugin `meta-ads`.

## Commands

| Command | What it does |
|---|---|
| `accounts` | The ad accounts this client's token can see. |
| `report --level L --period P` | **Numbers.** Spend, impressions, clicks, reach, the app funnel and their costs and rates, for one period or two (`--vs`). Every page fetched, checked against Meta's own total, saved as CSV. |
| `script --file <it>.py` | **Anything the saved reports can answer that `report` doesn't show** (below). Shows a table only after its checks. |
| `tools` | Every tool Meta's server has today, each marked `reads` or `changes`. |
| `tools --tool <name>,<name>` | Those tools' descriptions and arguments in full. |
| `call --tool <tool> --args '<json>'` | Runs one reading tool: for Meta's own analysis (anomaly, trend, benchmarks, opportunity score), creatives, previews and audiences. |
| `change-propose --changes <file>` | Saves calls of the tools marked `changes` as one proposal to approve. |

### `report`, for every number

| Option | Values |
|---|---|
| `--account` | only to read another ad account than the chat's own (each Meta ad account is a Bob resource with its id; `report` uses it by default) |
| `--level` | `ad_account`, `campaign` (default), `adset`, `ad` |
| `--period` | Bob's period words, the same as for Google Ads: `yesterday`, `last week` (last full Monday–Sunday), `wow`, `mom`, `mtd`, `yesterday_vs_sdlw`, or a date. Or `--from YYYY-MM-DD --to YYYY-MM-DD` |
| `--vs` | the period to compare with: `previous` (same length, just before), a period word, or `FROM..TO`. Words that already mean two periods (`wow`, `mom`, `mtd`) compare without it |
| `--by` | `total` (default), `day`, `week`: one row per entity, or per entity per day or week |
| `--breakdown` | `publisher_platform` (Facebook, Instagram, Threads, …) or `platform_position` (feed, stories, reels, …) |
| `--campaign` | only these campaigns: ids, comma separated |
| `--args` | **any of Meta's own `ads_get_ad_entities` arguments** as JSON, e.g. `filtering`, `sort`, `action_attribution_windows`, more `fields` (added to the defaults). Use this rather than `call` whenever you need numbers, so they are still fetched in full, unpacked, checked and saved |

It prints the totals table (with the comparison and changes when there are two periods), the file paths and
any notes. Read the CSV with pandas for anything the summary doesn't show; don't add numbers up by hand.

- **Names are Meta's own**: `amount_spent` (spend), `mobile_app_install`, `omni_complete_registration`,
  `omni_add_to_cart`, `app_custom_event_fb_mobile_purchase`, `omni_purchase_values`, `reach`, `frequency`.
  Registration, add-to-cart and purchase value are Meta's "omni" fields: app and web together.
- **Worked out from totals**, never averaged: `cpm`, `ctr_percent`, `cpc`, `cost_per_install`,
  `cost_per_registration`, `cost_per_add_to_cart`, `cost_per_purchase`, the step-to-step funnel rates and
  `purchase_roas`.
- **With two periods** it also says why spend moved (volume vs CPM), why each funnel step moved (impressions ×
  click rate × events per click), and which entities moved spend and each step most.
- **Attribution, say which window every number uses.** The conversion columns (`mobile_app_install`, purchases,
  …) always use each ad set's own attribution setting, shown in the header (e.g. `1d_view_1d_click`, which
  includes view-through). The `results_<window>` and `cost_per_result_<window>` columns are each ad set's
  **optimisation event** under the windows asked: by default `default` plus the account's setting (7d_click unless
  the Admin chose another on the account). Meta gives them only at `adset` or `ad` level, and only for the event
  each ad set optimises for; the "Results by optimisation event" table adds them up per event, never across
  events. For a click-based number (e.g. comparing with Google), use `--level adset` and the `results_` columns.
- **Reach and frequency** are Meta's own totals for the period; never add reach across days, entities or
  platforms.
- **Read the notes**: `CHECK FAILED` (the rows don't add up to Meta's total: say so, don't hide it),
  "couldn't check" (Meta gave no total for that scope: say the numbers weren't checked), `INCOMPLETE` (cut off
  at the page limit: narrow it), and "conversions may still rise" (the period ends inside the attribution window).
- Each ad set's `optimization_goal` and `promoted_object` say what it optimises for: judge it on that event.
- With Advantage+ placements, the platform split is Meta's choice, not a setting: explain it, don't
  recommend moving spend between platforms unless placements are set by hand.

### `script`, for working on saved reports

When the answer needs the saved rows cut or combined another way (a campaign group, two reports side by side, a
ranking), write a short Python script, save it as a `.py` file here, and run `script --file <it>`:

```python
from meta import reports, load, totals, add_ratios, output

output(reports(), "Saved")                                   # level, breakdown, by, dates and file of each
rows = load("meta-report-adset-day-2026-12-07_2026-12-13.csv")   # as `report` printed it
output(totals(rows, by="campaign_name"), "By campaign")      # sums, then cpm, ctr_percent, cost_per_install ...
```

Measures that add up (amount_spent, impressions, clicks, mobile_app_install ...) must total a loaded report's own,
or pass `part=True` for a filtered or top-N table. Ratios are worked out from totals (`totals`, `add_ratios`), never
averaged. Reach and frequency count people: show them as a report gives them, at the level and period it was pulled.
`examples/by_campaign.py` runs as it is. A table the script saves is a file: pass it on, never retype it.

### `call`, for everything else

Meta adds tools and changes their arguments over time, so before the first `call` of a tool in a chat, run `tools --tool
<name>` and use the argument names it lists. Don't guess them. Every answer is saved to a file (its path is printed): read
that file with code, never copy rows by hand. A `call` answer is one page: when it says MORE PAGES, use `report`.

**What was changed, when and by whom** (a budget, a bid, a status, in Ads Manager or anywhere else): `call --tool
ads_account_get_activity_logs`, with the arguments `tools --tool` lists. Give the time window yourself, since Meta may return
only recent days without one, and say which days it covers. Bob's own ledger knows only the changes made through Bob, so
"nothing in the ledger" is not "nothing changed". If an entry has no old or new value, say so; don't work it out.

Say "Meta doesn't have it" only after looking through the whole `tools` list: a tool may have a name you don't expect.

## Method

1. **Account:** the chat's Meta ad account (its resource) is the default; read its `About.md` in the wiki first,
   as for any account. Use `--account` only when the person asks about another one (`accounts` lists them).
2. **Period:** take the period the person gives and pass it to `report` as a period word or dates; say the
   dates it used. Compare like with like (same length, same weekdays): `--vs previous` does that.
3. **Numbers:** from `report`, never estimated or added up by hand. State the currency.
4. **Why it moved:** start from `report --vs` at campaign level, then go down (ad set, ad) and across
   (`--breakdown publisher_platform`) where it moved most. Use `ads_insights_anomaly_signal`,
   `ads_insights_performance_trend` and the benchmark tools as a second opinion.
5. **Answer:** lead with the answer in one or two lines, then a short table, then what to look at next.
   Large results are saved to a file in the run's output folder; the command prints its path.

## Changing ads

1. Find the tools with `tools --changes`, then their arguments and units with `tools --tool <name>`: never from memory.
2. Agree the changes with the person, then `change-propose --changes <a JSON file or JSON>` (or the CSV a script
   saved with `tool`, `args` as JSON and `rationale` columns, when a script worked out the changes):

```json
[{"tool": "ads_create_campaign", "args": {"name": "Pune - Installs"}, "rationale": "why"},
 {"tool": "ads_create_ad_set", "args": {"campaign_id": "$1.id", "name": "Christmas"}}]
```

3. The person approves the proposal, and it goes live with `change-apply` through `bob_make_live`.

- `args` are Meta's own; the example's are only examples. The chat's ad account is filled in. `"$1.id"` is the id change
  1 creates, so a campaign, its ad sets, creatives and ads fit in one proposal, in the order they are made.
- **Money:** Meta may take budgets and bids in the currency's smallest unit (paise, cents). Compare the unit Meta states
  with the value now on the proposal's page, and tell the person the amount in rupees or their currency.
- **New things start paused** unless told otherwise; `ads_activate_entity` turns them on and can spend at once. Propose
  it in the same proposal only if the person asked for it to go on; the page says what turns on.
- A budget sits on the campaign or on its ad sets, not both: read `daily_budget` and `lifetime_budget` with `report` first.
- **Deletions** may not be undone: propose one only when the person asked for it by name, and say what goes.
- One problem saves nothing: fix it and propose again. A change whose value moved since is held, with its reason.
- Changes are sent one at a time. If Meta refuses one, what needs it isn't sent and the rest go ahead. If Meta gives no
  clear answer, it stops there: ask the person to check Ads Manager before anything is sent again.

## What it can't do

- **Change what it can't check is the account's**: an existing custom audience, a catalog, a pixel and the like. The
  proposal says so; that is done in Ads Manager.
- **Errors:**
  - "not connected" or "token refused": the Admin needs to enter a new system-user token on the client's
    PLUGINS → meta-ads → CONNECTION. Never ask anyone to paste a token in chat; if one is pasted, say to
    treat it as exposed and rotate it.
  - "no access to this account": the system user hasn't been given that ad account in Business Settings.
  - a change is refused for permission, or a tool that changes things is missing from `tools`: the token needs `ads_management`, and the system
    user campaign management on the ad account. The Admin arranges both.

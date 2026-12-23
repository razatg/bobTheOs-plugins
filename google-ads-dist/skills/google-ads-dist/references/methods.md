# How to read Google Ads numbers

One way to look at the numbers: what to compare, in which order, and what is worth saying. The thresholds here are
starting points, not rules: use the account's own history and the person's view when they say otherwise, and say
which you used. The code is yours to write.

## What counts as a real change

One way to decide what is worth attention (not by itself a reason to change anything):

| Metric | A starting point |
|---|---|
| Primary goal conversions | more than 10% |
| Cost | more than 15% |
| CTR % | more than 1 percentage point |
| CTI % or conversion rate % | more than 1 percentage point |

- Rank by contribution to the change in absolute terms, not by percent change: a small campaign that doubles matters
  less than a big one that slips 8%.
- Say when a ratio's denominator is zero, and when volume is small (under about 10 conversions) the ratio is noise.
- State the exact dates of every period.

## Comparing periods

- Weeks: full ISO weeks, Monday to Sunday (`periods.last_week()`, `periods.week_before_last()`). A full week is a whole
  signal; a partial one is not.
- Months: month to date against the same days of last month (`periods.month_to_date()`,
  `periods.same_days_last_month()`), or whole months. Don't read much into fewer than 7 days.
- Yesterday against the same day last week, not the day before (weekday patterns).
- A campaign in one period and not the other has started or stopped: say so.

## Why a number moved (top down; show each step before going deeper)

1. The account: what moved, by how much, in which direction.
2. Networks (`network_daily`): which network carries most of the absolute change.
3. Campaigns (`campaign_daily`): the largest absolute contributors. Separate volume movers (impressions and clicks
   moved, efficiency steady: budget, targeting, auction) from efficiency movers (CTI or conversion rate moved,
   impressions steady: bids, creatives, conversion setup).
4. Ad groups (`adgroup_primary_conversion_period`), only when one campaign carries over 30% of the change or the
   person asks. Its primary_conversions are the account's primary conversion actions: label them, don't mix them
   with installs or in-app conversions.
5. Change history (`change_history`): bid, budget, status, conversion-action or asset changes on those campaigns in or
   just before the period. Say a change coincides with a shift, never that it caused it.

## Creatives

- Google labels each asset BEST, GOOD, LOW, LEARNING or blank (`performance_label`). It is Google's view of the
  asset against others in the same ad, not a verdict on its own.
- One way to look at it: LOW assets with enough impressions (the account's `creative_min_impressions`), compared with
  their own campaign's totals - CTR below 90% of the campaign's, CTI below 90%, CPC above 110%. Two or more of those
  suggest changing it; one, waiting a week. Other good reasons to change an ad: a new offer, a launch, a gap (an ad
  with room for more text or images), or the person's own idea.
- Look for a pattern: asset type, field type, ad group, language, message.
- Text, images and videos can be changed here (`ads-propose`), and new ad groups added (`campaign-propose`). Media
  bundles (HTML5) can't: say "review" and what you would change.

## Bids and budgets

See `bid-budget-algorithm.md`. The account's limits are its settings: `cac_ceiling`, `bid_budget_change_pct`,
`bid_budget_cooldown_days`. Proposals are checked against them again when they go live.

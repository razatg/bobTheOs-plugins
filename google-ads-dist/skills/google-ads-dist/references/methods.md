# How to read Google Ads numbers

The account's methods: what to compare, in which order, what to get for it, and what is worth saying. Follow them by
default, with the account's settings for their thresholds, and say which you used. If you see a better way for the
question, propose it: what the method would do, what you would do instead, and why; show both for an analysis, and
ask before using yours for a change. The code is yours to write.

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

- Weeks, two ways; say which you used. Calendar weeks, Monday to Sunday (`periods.last_week()`,
  `periods.week_before_last()`), when the person says "last week". Rolling weeks, the last 7 days against the 7 before
  (`periods.last_days(7)` and its `.before()`), for week-on-week trends and the bid method. A partial week is not a
  whole signal.
- Months: month to date against the same days of last month (`periods.month_to_date()`,
  `periods.same_days_last_month()`), or whole months. Don't read much into fewer than 7 days.
- Yesterday against the same day last week, not the day before (weekday patterns).
- A campaign in one period and not the other has started or stopped: say so.

## Why a number moved (top down; show each step before going deeper)

Get each step's data only when you reach it. The period datasets (`account_network_period`,
`campaign_network_period`) give one row per network or campaign for exactly the dates asked: far smaller than the
daily ones, and enough for steps 1 to 3.

1. The account: what moved, by how much, in which direction.
2. Networks: which network carries most of the absolute change.
3. Campaigns: the largest absolute contributors. Separate volume movers (impressions and clicks
   moved, efficiency steady: budget, targeting, auction) from efficiency movers (CTI or conversion rate moved,
   impressions steady: bids, creatives, conversion setup).
4. Ad groups (`adgroup_primary_conversion_period`), only when one campaign carries over 30% of the change or the
   person asks. Its primary_conversions are the account's primary conversion actions: label them, don't mix them
   with installs or in-app conversions.
5. Change history (`change_history`): bid, budget, status, conversion-action or asset changes on those campaigns in or
   just before the period. Say a change coincides with a shift, never that it caused it.

Then say, in this order: the account's movement in a sentence; the networks (now, before, change, change %); the
campaigns that drove it and whether by volume or efficiency; the ad groups if you went there; the changes that
coincide; the most likely cause in a sentence; and what to look at before changing bids or budgets.

## Creatives: which to change

- Google labels each asset BEST, GOOD, LOW, LEARNING or blank (`performance_label`). It is Google's view of the
  asset against others in the same ad, not a verdict on its own.
- Data: the last 15 days (the account's `creative_lookback_days`) unless the person says otherwise, for text
  `creative_headline_period` and `creative_description_period` (one row per asset for the period), or your own
  `--gaql` query filtered to what the method looks at. Don't pull every asset for every day: on a large account it
  runs out of memory, and the method needs none of it.
- The method: LOW assets with at least the account's `creative_min_impressions`, against their own campaign's totals
  from all its assets: CTR below 90% of the campaign's, CTI below 90%, CPC above 110%.
  - **Act** (two or more worse): pause it if there is nothing better to put in, or replace it.
  - **Watch** (one worse): look again in a week.
  - LOW videos and media bundles (HTML5): "review", and say what you would change; they aren't made here.
- Say it as: how many to act on out of how many LOW; the pattern (asset type, field, ad group, language, message);
  then the table.
- Other good reasons to change an ad: a new offer, a launch, a gap (room for more text or images), the person's idea.

## Creatives: writing new text

One new line per asset, written from that asset's own evidence: the line it replaces (what it tried to say, and why
it is LOW against the campaign), its ad group (the use case, the place, the language) and the ad's other text, so the
new line says the same job better rather than something unrelated.

How good copy reads:

- **Benefit and offer first.** The outcome the person gets, and the offer if there is a true one, in the first words,
  not behind wordplay.
- **Specific, not hype.** A concrete fact (a price, a time, a place, a real product detail) beats an adjective. Use
  only facts you have: the current text, the account's settings and notes, the person. Never invent a number or an
  offer.
- **Human, to one person.** Plain and conversational, as if to one smart customer; not templated.
- **Useful before selling.** Where there is room (a description), a practical reason or tip beats self-praise.
- **Plain and quick.** Short words, one idea, one clear action, readable at a glance on a phone.

The limits:

- Headlines up to 30 characters, descriptions up to 90 (`ads-propose` refuses longer ones).
- Each line works on its own and beside the ad's other text and images.
- Keep a proper noun in the current text (a place, a landmark, a neighbourhood): change the words around it, never
  swap it for a generic term. Keep the account's protected names and true offers.
- Don't reuse text that is GOOD or BEST elsewhere in the same ad group: it is already running there, and in the same
  ad Google refuses it. It can show what works; the new line is yours.
- Natural punctuation, few exclamation marks: guidance, not a rule.

You write each line yourself; a rule or template in code is not writing. Put them in a small file keyed by asset id,
then have the script that chose the assets join it in and write the edits table (ad_id, field, old, new, source,
rationale). Pass the CSV `output()` saved to `ads-propose`, so no id or old text is retyped. Text, images and videos can be changed here
(`ads-propose`), and new ad groups added (`campaign-propose`).

## Bids and budgets

See `bid-budget-algorithm.md`. The account's limits are its settings: `cac_ceiling`, `bid_budget_change_pct`,
`bid_budget_cooldown_days`. Proposals are checked against them again when they go live.

# Reading DV360 numbers

The account's methods: follow them by default and say which you used. If you see a better way for the question,
propose it: what the method would do, what you would do instead, and why, and show both. Say what the data shows, and
call anything beyond it a likely cause.

## What moved spend

Split a change in spend into volume and price, by campaign or insertion order: the change in impressions at the old
CPM is volume; the rest is the change of CPM on today's impressions. Lead with the campaigns that moved spend most in
absolute terms, and say for each whether it bought more or paid more. A campaign in one period only has started or
stopped: say so.

## Budgets and pacing

- **Expected** is each budget spread evenly over its own dates. It is not DV360's own pacing. A pacing type of `ahead` or
  `asap` is meant to spend early.
- **Difference** is actual - expected: negative is underspent. Give the underspent and the overspent sums separately; one
  can hide the other in a total.
- A paused insertion order still has an expected spend: its status often explains the gap. Asked whether a city or
  product is behind, judge what runs now (active, its dates not over) and name the paused budgets beside it: a new
  insertion order may have replaced them. Ask when that changes the answer.
- Line items often have no budget of their own. Judge those by insertion order, and don't add line item budgets up to an
  insertion order's.
- Don't add up rows whose `unit` differs (a currency and impressions).

## When ads run and stop (youtube_hourly)

The budget probably runs out each day when these come together:

- impressions fall sharply after the evening peak, and are higher at midnight than at 11 pm: normal evening demand fades,
  it doesn't restart at midnight;
- spend is almost the same every day;
- pacing is near 100%, and CPM is steady through the day.

Count hours by how much ran, not by whether anything did: a few ads often still run after the cap, so "active 24 hours"
can hide it. More budget would likely add evening impressions; ask before suggesting an amount.

**Delivery stopped:** an hour after which nothing ran until the end of the period. Check `status` and the budget's dates
in `budgets` first; otherwise it takes DV360 to say why (paused, payment, policy, creatives).

**Underspending all day** with no evening stop points more to bids, targeting or frequency caps than to budget.

None of these can show a creative problem behind full spending: an advertiser can lose most of its eligible impressions
to "No eligible creatives" and still spend its whole budget. Only the DV360 screen shows that.

## Reach

- Never add reach up or average frequency: the same person can be in several rows.
- Reach takes up to 3 days to complete. An empty cell often means too few impressions.

## Freshness

DV360 can correct its numbers for up to 31 days, and today's keep rising. The `Data:` line under the tables says when
each dataset was pulled; `fetch` again when that matters.

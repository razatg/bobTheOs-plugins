---
name: bob-performance-analysis
description: Use when answering Google Ads performance questions — yesterday-vs-SDLW, WoW/MoM/MTD account comparisons, ISO-week and calendar-month comparisons, named campaign-segment comparisons, delta diagnosis, creative-underperformance diagnosis, change-history summaries, and suggesting what to ask. Bid/budget, creative-copy edits and static images each have their own skill.
---

# Google Ads performance

Start with the question, then get only the data it needs. These are ready recipes; mix them or go your own way
(`bob-wings-it`) when they do not fit.

- Yesterday against the same day last week: [account-yesterday-vs-sdlw](references/account-yesterday-vs-sdlw.md)
- Week, month or month-to-date for the account: [account-period-comparison](references/account-period-comparison.md)
- Two ISO weeks or calendar months: [calendar-period-comparison](references/calendar-period-comparison.md)
- A named group of campaigns: [campaign-segment-comparison](references/campaign-segment-comparison.md)
- Why something moved: [delta-diagnosis](references/delta-diagnosis.md)
- Weak creatives: [creative-underperformance](references/creative-underperformance.md)
- What the team changed: [change-history-summary](references/change-history-summary.md)
- What can I ask: [question-suggestions](references/question-suggestions.md)

## Data

- Stored `change_history` and `bid_budget_inputs` are good for 3 days after their last date, `creative_period` for 7.
  Period tables must match the dates exactly.
- `fetch` splits long campaign, ad group and creative pulls into 7-day parts by itself; aggregate over the whole
  range. Give it `--reason` and the person's question, for the pull log.
- Count conversions by the account's primary goal unless asked for another.

## Answer

The answer in a sentence or two, a table (now, before, change, change %), what drove it, and what you would do next.
Test your main explanation against another plausible one before you give it. Mention a caveat only when it matters.

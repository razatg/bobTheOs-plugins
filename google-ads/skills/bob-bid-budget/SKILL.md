---
name: bob-bid-budget
description: Use when answering bid and budget questions for Google Ads app campaigns — what to change, proposing changes, making them live, and whether past changes worked.
---

# Bids and budgets

## Decide what to change

Look at spend against budget, CPI and CPA against the goal, volume, conversion maturity and recent changes
(`brief --focus bids`, `change_history`). Any method is fine, including the person's own: scale every budget in
line with a target, move money between cities, hold a total. Work it out in Python when no command does it.

`bid-budget-recommend` is one ready-made method ([how it works](references/algorithm.md)): it compares this week's
CPI and CPM with the two weeks before. Use it when asked what to do this week with no other method given. Its holds
are opinions; judge them.

Current bids and budgets come from `bid_budget_inputs`. `target_cpa` there is the average over the period pulled, so
a campaign whose bid just changed can differ from its live setting.

## Propose

Give `bid-budget-propose --changes` your table: a CSV or JSON file, or JSON. Each row has `campaign_id` (or its
exact `campaign_name`) and `target_cpa` and/or `daily_budget`, the new values in the account's currency;
`rationale` is optional, or one `--rationale` for all.

It fills in names, current values and budget ids, leaves out rows that change nothing and says what could not go
live. If it refuses something, fix that row and run it again. Show the person the changes, the total effect on
spend, the main risk and when you would check the result.

## Did it work?

Find the proposal (`bob_search`, kind `proposal`); its page says what went live and when. Compare the same number of
full days before and after, leaving out days whose conversions are still coming in, against campaigns that were not
changed. Say supported, contradicted or too early. If a decision was recorded, review it with
`./bob decision review`.

## Answer

Your call first, then the table (campaign, now, new, why), what you would leave alone and why, and the next step.

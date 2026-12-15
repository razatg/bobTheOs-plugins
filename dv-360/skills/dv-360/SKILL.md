---
name: dv-360
description: "Use for questions about Display & Video 360 (DV360, DBM, programmatic display and video): impressions, clicks, CTR, spend, CPM and conversions over a period or against another one, budget against actual spend and pacing, underspend or overspend, why impressions were lost, unique reach and frequency, by campaign, insertion order (IO) or line item. Read-only."
---

# Display & Video 360

Run every command with the `bob_plugin_run` tool, plugin `dv-360`. It reads the chat's advertiser.

## Which command

| The person asks | Run |
|---|---|
| How did we do, what changed, which campaign moved | `report` |
| Are we on budget, what is underspent or overspent | `budget` |
| Why are we losing impressions, why isn't it delivering | `budget`, then `impression-loss` |
| How many people did we reach, how often | `reach` |
| It fails, or it is new for this client | `check-setup` |

## Dates

The same words as Google Ads and Meta Ads, on every command but `check-setup`:

- `--period`: `yesterday`, `last week` (the last full Monday–Sunday), `wow`, `mom`, `mtd`, `yesterday_vs_sdlw`, or
  one date. Or `--from YYYY-MM-DD --to YYYY-MM-DD`.
- `--vs`, on `report` only: `previous` (same length, just before), a period word, or `FROM..TO`. `wow`, `mom`,
  `mtd` and `yesterday_vs_sdlw` already compare two periods. The other commands use the first of the two.

Say the dates the answer covers. If the person gave none, use `last week` and say so.

## Reading the answers

- **Spend** is DV360's "Revenue (Advertiser Currency)", not media cost. Say the currency.
- **Expected spend** (`budget`) is each budget spread evenly over its own dates. It is not DV360's own pacing.
  A pacing type of `ahead` or `asap` is meant to spend early. A paused insertion order still has an expected spend:
  its status often explains the gap.
- **Difference** is actual − expected: negative is underspent, positive is overspent. Give both; one can hide the
  other in a total.
- `NA` means there is no number, never zero. Say why, from the note beside it.
- **Line items** often have no budget of their own (unlimited, or set automatically): judge those at insertion
  order level. Don't add line item budgets up to an insertion order's.
- **Impression loss** shares are of the losses reported, not of all available impressions. Don't call them a "loss
  rate", and don't turn them into lost money.
- **Reach** is never added up across rows, or worked out from other numbers.
- Pass on the notes under an answer. `CHECK FAILED` means the rows don't add up to Google's own total: say so.

## Method

1. Start at `campaign` (or `insertion-order` for budgets), then go down with `--level` and `--campaign` where the
   number moved most.
2. For underspend: check the status and pacing type in `budget`, then the main reasons in `impression-loss`. Say
   what the data shows, and call anything beyond it a likely cause, not a fact.
3. Answer in one or two lines, then a short table, then what to look at next. Every row is in the CSV whose path
   the command prints.

A report can take several minutes. If the command says Google is still making it, run the same command again: it
picks up the same report. The same question on the same day is answered from the saved file.

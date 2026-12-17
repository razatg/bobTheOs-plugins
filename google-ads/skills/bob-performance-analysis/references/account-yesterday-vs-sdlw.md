# Account Yesterday Vs SDLW

Use for questions like:

- "What was performance yesterday?"
- "What happened yesterday vs same day last week?"
- "How did the account do yesterday compared to SDLW?"

## Intent

`account_performance_comparison`

## Date Logic

- Current period: yesterday (D-1).
- Baseline: same day last week (D-8).
- State the exact dates in the answer.

## Required Inputs

- The account's settings and goals (`./bob resources google-ads` names the account; commands read its settings themselves)
- Two `account_network_period` processed slices — one for yesterday, one for SDLW

## CLI Commands

Bootstrap pre-fetches these. Check what's available, then aggregate:

```bash
./bob data-manifest --query account_network_period --from <start> --to <end>
# Repeat for yesterday and SDLW using their resolved exact dates.
./bob aggregate --grain account_network_period --from <start> --to <end>
```

To re-fetch if missing:

```bash
./bob fetch --query account_network_period --from <yesterday> --to <yesterday>
./bob fetch --query account_network_period --from <sdlw> --to <sdlw>
./bob aggregate --grain account_network_period
```

## Output

- Lead with primary goal movement (absolute delta and percent delta).
- Full metric table: impressions, clicks, cost, installs, in_app_conversions, CTR %, CPC, CTI %, conversion_rate %.
- Per-network breakdown from the two slices (Search, Display, YouTube, Play).
- Mention zero-denominator ratios explicitly.

## Significance Threshold and Auto-Escalation

Apply the shared significance thresholds and auto-escalation rule in `references/_common.md`, using the yesterday vs SDLW windows.

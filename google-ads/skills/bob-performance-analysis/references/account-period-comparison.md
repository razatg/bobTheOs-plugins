# Account Period Comparison

Use for questions about WoW, MoM, MTD, or account-level trend summaries.

## Intent

`account_period_comparison`

## Required Inputs

- The account's settings and goals (`./bob resources google-ads` names the account; commands read its settings themselves)
- Two `account_network_period` processed slices for the requested period

## Period Definitions

| Period | Current window | Baseline window |
|---|---|---|
| WoW | last 7 days (D-7 to D-1) | prior 7 days (D-14 to D-8) |
| MoM | last 30 days (D-30 to D-1) | prior 30 days (D-60 to D-31) |
| MTD | 1st of this month → D-1 | 1st of prior month → same day of prior month |

Always state the exact date windows used. Flag if a period is incomplete (e.g. MTD with only 3 days elapsed).

## CLI Commands

Bootstrap pre-fetches WoW, MoM, and MTD. Check what's available, then aggregate:

```bash
./bob data-manifest --query account_network_period --from <start> --to <end>
# Repeat for each resolved comparison window; aggregate only the exact dates.
./bob aggregate --grain account_network_period --from <start> --to <end>
```

To re-fetch a specific period on demand:

```bash
./bob fetch --query account_network_period --from <start> --to <end>
./bob aggregate --grain account_network_period
```

## Output

- One compact table per requested period (or combined if multiple periods asked together).
- Prioritize: primary goal conversions, cost per goal, spend, volume.
- Include: impressions, clicks, cost, installs, in_app_conversions, CTR %, CPC, CTI %, conversion_rate %.
- Include per-network breakdown when available.
- Flag incomplete periods (e.g. "MTD is only 3 days; treat as directional").

## Significance Threshold and Auto-Escalation

Apply the shared significance thresholds and auto-escalation rule in `references/_common.md`, using the requested period's date windows.

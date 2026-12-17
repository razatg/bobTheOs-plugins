# Creative Underperformance

Use for questions asking which creatives are underperforming after enough delivery.

## Intent

`creative_underperformance`

## Required Inputs

- The account's settings and goals (`./bob resources google-ads` names the account; commands read its settings themselves)
- `creative_period` processed slice (impression-filtered, complete 30-day window assembled from granular pulls of at most 7 days each)

## CLI Commands

**Step 1 — Aggregate creative data (bootstrap fetches this; re-run if >7 days old):**
```bash
./bob aggregate --grain creative_period
# Output: data/processed/creative/<account>_<start>_<end>.csv
```

If bootstrap data is stale:
```bash
./bob fetch --query creative_period --days 30 --reason "creative underperformance review"
./bob aggregate --grain creative_period --from <start> --to <end>
```

**Step 2 — Run the underperformance slicer:**
```bash
./bob slice-creatives
# Output: printed table + pattern analysis
# Optional: --output FILE to save full flagged CSV
```

Next, when asked: new text for LOW assets is the `bob-creative-copy` skill; new images are `bob-static-images`.

## What `slice-creatives` Does

1. Filters to `performance_label = LOW` AND `impressions ≥ creative_min_impressions` (profile default: 50,000). BEST, GOOD, LEARNING, and blank labels are excluded.
2. Computes campaign-level aggregate metrics (CTR%, CTI%, CPC) from all eligible creatives in the same campaign.
3. Flags each LOW creative:
   - **low-action** — 2 or more of: CTR% below 90% of campaign avg, CTI% below 90% of campaign avg, CPC above 110% of campaign avg. These need a decision (pause or replace).
   - **low-watch** — only 1 metric worse. Monitor for another week.
4. Pattern analysis on low-action set: asset type breakdown, field type breakdown, common name/ad-group tokens.

## How Bob Presents Results

Lead with the headline count, then the pattern finding, then the per-asset table.

**Example:**
> 166 Low-Action assets out of 504 LOW-label creatives. The pattern is clear — English-language TEXT ads in Bike campaigns are the main drag. HEADLINE and DESCRIPTION copy in ATL-Breakup and Generic-Cricket ad groups is underperforming on CTR and CTI against their campaign benchmarks. Here's what to act on:

Then show the low-action table from the CLI output.

## Suggested Actions

- **pause**: low-action text asset with no good replacement
- **replace text** or **replace image**: low-action asset worth another try (`bob-creative-copy`, `bob-static-images`)
- **review media**: LOW `YOUTUBE_VIDEO` or `MEDIA_BUNDLE` asset — review for refresh; no automated generation path yet
- **observe**: low-watch — monitor for one more week before acting

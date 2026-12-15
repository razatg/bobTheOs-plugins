# dv-360 — Display & Video 360 for Bob

Answers questions about a DV360 advertiser: metrics over a period, budget against actual, why impressions were
lost, and unique reach. Read-only.

| Command | What it answers |
|---|---|
| `report` | Impressions, clicks, CTR, spend, CPM, conversions, and what changed (`--vs`) |
| `budget` | Expected against actual spend, over and under |
| `impression-loss` | Lost impressions by reason, per insertion order |
| `reach` | Unique reach and average frequency |
| `check-setup` | Whether the key, the access and each report work |

Dates work as in `google-ads` and `meta-ads`: `--period "last week"`, `--from`/`--to`, `--vs previous`.

## Connect it

1. In Google Cloud: enable the **DoubleClick Bid Manager API** and the **Display & Video 360 API** in a project,
   create a service account there, and make a JSON key for it.
2. In DV360: give the service account's email **read-only** access to the advertisers. The DV360 API has no
   read-only permission of its own, so this role is what keeps the key read-only.
3. In Bob, the Admin enters the key on the client's PLUGINS tab and adds each advertiser by its ID.
4. Run `check-setup`.

Keep the same service account when the key changes. Google lets only the account that made a saved query run it;
with another account the plugin makes its queries again.

## How it gets its numbers

- **Reports** come from the Bid Manager API. Each kind of report is a saved query, made once per advertiser and
  run again with new dates. Its title at Google is `bob-dv360 | <advertiser> | <report> | <code>`; the code changes
  when the report's columns do. Ids are kept in `queries.json` in the advertiser's data folder.
- **The same report on the same day** is read from the saved file. The next day Google is asked again, because
  DV360 can correct its numbers for up to 31 days.
- **Budgets, dates, status and pacing** come from the DV360 API, so an insertion order that spent nothing still
  shows.

## To confirm on a real account

- Which report type gives impression loss. The plugin tries `STANDARD`, then `INVENTORY_AVAILABILITY` (Google
  keeps that one for 30 days), and remembers the one that works.
- Insertion order budgets set in **impressions**: Google's reference says budget amounts are in millionths and
  makes no exception for these, so they are read that way. Compare one with DV360.
- The headings in Google's files. A different one stops the command with the headings it found, not a wrong number.

## Run and test it

```bash
uv run python -m unittest discover -s tests -t .
```

On your own computer, set `DV360_SERVICE_ACCOUNT` (the path to the key file, kept outside this folder) and
`BOB_RESOURCE_ID` (the advertiser ID), then run:

```bash
uv run python run.py check-setup
```

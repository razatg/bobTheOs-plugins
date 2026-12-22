# dv-360 — Display & Video 360 for Bob

Answers questions about a DV360 advertiser: metrics over a period, budget against actual, when YouTube ads run and stop,
why impressions were lost, and unique reach. The plugin pulls the data and gives the agent a library (`dv360`); the agent
answers each question by writing a short script. Read-only.

| Command | What it does |
|---|---|
| `fetch` | Pull a dataset, or `--all`: daily delivery and today's budgets |
| `script --file <py>` | Run the agent's script; show the tables it hands to `dv360.output` after the checks |
| `check-setup` | Whether the key, the access and each report work |

The datasets and the library: [skills/dv-360/SKILL.md](skills/dv-360/SKILL.md).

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
- **What was pulled today** is not pulled again. The next day Google is asked again, because DV360 can correct its
  numbers for up to 31 days. An empty report is never kept as the answer.
- **Budgets, dates, status and types** come from the DV360 API, so an insertion order that spent nothing still shows.
- **A pull is refused** when its rows don't add up to Google's own total.

## The checks on every script

- **Totals add up:** each impressions, clicks, spend, conversions, views or lost column of a whole breakdown equals the
  data's total; a part (`part=True`) is no more than it.
- **Rates recomputed:** each CTR, CPM, CPC, CPV, cost per conversion or pacing column is worked out again from its row.
- **Data through the library:** reading the pulled files directly is refused. `load` stops on a missing day.

## What Google does not give

- **YouTube & partners loss reasons.** Reports leave them out; they are only on the DV360 screen. Checked on a real
  advertiser, by insertion order and by line item.
- **Impression share beside the hour.** Google refuses the two in one report.

## To confirm on a real account

- Which report type gives impression loss for real-time bidding line items. The plugin tries `STANDARD`, then
  `INVENTORY_AVAILABILITY` (Google keeps that one for 30 days), and remembers the one that works.
- Insertion order budgets set in **impressions**: Google's reference says budget amounts are in millionths and
  makes no exception for these, so they are read that way. Compare one with DV360.

## Run and test it

```bash
uv run python -m unittest discover -s tests -t .
```

Made-up data, no key, no network. The skill's example scripts run in the tests too. On your own computer, set
`DV360_SERVICE_ACCOUNT` (the path to the key file, kept outside this folder) and `BOB_RESOURCE_ID` (the advertiser ID),
then run:

```bash
uv run python run.py check-setup
```

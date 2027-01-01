# Changelog

Each version's changes, newest first. The Admin reads this before approving an update.

## 7

- `fetch` says data pulled today is current (`current (pulled today at 12:27)`), not "--again pulls it anew": agents
  read the hint as an invitation to pull again. `--again` is for when the person says the numbers changed.

## 6

- The skill: decide what the question needs before pulling; `fetch --all` only when it needs everything. The examples
  say the data they need (pacing needs the month's delivery and today's budgets, not everything).
- What moved spend (volume against price) is in `references/methods.md`, not only in an example. The methods say to
  follow them or propose a better way out loud.

## 5

- `fetch --report <name>.json`: pull a report you define - its type, dimensions and metrics from the plugin's column
  names - so Google groups and sums the data the way the question needs (spend by insertion order and day, say). A
  report with spend names the currency. Its name becomes a dataset `load()` reads, with the checks, and `fetch --query
  <name>` pulls it again.
- `script --file budget_pacing.py` runs one of the plugin's examples as it is, by name or by its path in the plugin.
- The built-in datasets, the key and the saved DV360 queries stay as they are.
- pandas 2.3.3 (was 2.3.2): it has a ready-made build for Python 3.14, where 2.3.2 had to be compiled and crashed.

## 4

- Fixed: asked about a city's pacing, the agent could answer "no budget" when there was one. Its own search looked for
  the city as a whole word, and names joined by underscores have none. The new `named(table, "Mumbai", "Kochi")` finds
  the text anywhere in a name, lists the names it matched, and stops with close spellings when it finds none.
- New example, `pacing_by_name.py`: what runs now against its budget, with paused and ended budgets apart.
- A table with no rows says to check the filter. A follow-up about other names or dates is worked out again.
- Commands, datasets, the key and the saved DV360 queries stay as they are.

## 3

- Follows Bob's plugin template (contract 1.3): the plugin pulls data and the agent writes a short script on it.
  `fetch` and `script` replace `report`, `budget`, `impression-loss` and `reach`; `check-setup` stays. The same
  questions still work, and any other cut of the data now does too.
- New: `youtube_hourly`, YouTube delivery by hour, to see when ads stop. Pulled only when asked for, at most 31 days.
- Fixed: an empty loss report was called "no impression loss". It now says Google gave no data, which report types were
  tried, and that YouTube's loss reasons are only on the DV360 screen. An empty report is asked for again.
- A pull whose rows don't add up to Google's total is refused, and every table is checked before it is shown.
- Adds one library: pandas. The key, the advertisers and the saved DV360 queries stay as they are.

## 2

- Fixed: `impression-loss` failed for every period, because DV360 calls the column "Impression Loss Reason", not
  "Rejection Reason". The saved DV360 query is kept; nothing needs setting up again.
- Removed a helper file that nothing used.

## 1

- First version: `report`, `budget`, `impression-loss`, `reach` and `check-setup`, read-only, with a service
  account.
- Not yet run against a real DV360 account. Run `check-setup` first: it also finds out which of Google's report
  types gives impression loss, which Google's documentation doesn't say.

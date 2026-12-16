# Changelog

Each version's changes, newest first. The Admin reads this before approving an update.

## 8

- `--name-contains` (`slice-campaigns`, `compare-weeks`, `compare-months`) lists the campaigns it counted, the
  first 10 by name. It finds text inside longer names too ("patna" is in "Vishakapatnam"), and nothing showed
  that. What is counted, the totals and the saved files are unchanged.

## 7

- Files are chosen by the period in their names, never by what else the folder holds. A stale per-type creative
  file (one image-only file from 9–23 Nov) no longer hides the newer general creative file, which had made every
  text asset invisible to `slice-creatives` and `suggest-creative-copy`. "Newest" now means the latest period
  for every command that picks one, including `suggest-static-banners` and `suggest-static-variants`.
- `bid-budget-recommend` uses only `bid_budget_inputs` and `change_history` pulls that reach the end of the
  current week. An older one used to be taken silently: budgets weeks old, and cooldowns that missed recent
  changes. It now says which to fetch.

## 6

- Contract ver_1.2. `fetch`, `bootstrap`, `brief`, `analysis` (both can pull data they don't have yet) and
  `suggest-static-banners` (downloads banner images) are marked `needs: network`. Every other command works on
  the pulled files alone, so Bob runs it with no network, and it can run on the computer of someone using Bob
  from their own Claude or Codex. Making changes live still runs only on Bob.

## 5

- Banner images download in Bob. The static-banner analysis downloads each image from the URL Google Ads gives
  (`tools/static_banners/analyze.py`); `package.yaml` now lists that host, `tpc.googlesyndication.com`, under
  `network`. Before, Bob blocked those downloads and each image was marked `download_failed`.

## 4

- Data pulls work again. Outside Bob, its libraries brought in OpenTelemetry 1.46, which garf-executors 1.5.0
  can't use (`cannot import name 'LoggingHandler'`), so every fetch failed. Its lock now holds them to the
  versions Google Ads ran on inside Bob, and its tests import garf's data-pull code.

## 3

- `slice-campaigns --current/--baseline` also take a date range (`YYYY-MM-DD..YYYY-MM-DD`), found among the
  account's processed files. A missing period or file now says what to fetch and aggregate instead of crashing.
- Those two options are described correctly in `package.yaml` (version 2 called them date ranges when they took
  only files).

## 2

- Moved out of Bob into its own folder of `bobTheOs-plugins`; the code is unchanged.
- Contract ver_1.1: libraries pinned in `pyproject.toml` and `uv.lock`; every command says what it does and the
  options it takes, so Bob's agent sees them.
- Carries its own tests (`python -m unittest discover -s tests -t .`).
- No longer declares a `connection:`; each person's Google sign-in (`sign_in:`) is how it reaches Google Ads.
- Hints that named the old `lib/datapull.py` now name `./bob <command>`.

## 1

- Google Ads inside Bob: performance pulls and comparisons, creative and bid/budget proposals, changes made live
  through Bob's approval.

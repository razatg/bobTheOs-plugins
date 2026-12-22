# Changelog

Each version's changes, newest first. The Admin reads this before approving an update.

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

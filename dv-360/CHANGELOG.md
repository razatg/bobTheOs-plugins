# Changelog

Each version's changes, newest first. The Admin reads this before approving an update.

## 2

- Fixed: `impression-loss` failed for every period, because DV360 calls the column "Impression Loss Reason", not
  "Rejection Reason". The saved DV360 query is kept; nothing needs setting up again.
- Removed a helper file that nothing used.

## 1

- First version: `report`, `budget`, `impression-loss`, `reach` and `check-setup`, read-only, with a service
  account.
- Not yet run against a real DV360 account. Run `check-setup` first: it also finds out which of Google's report
  types gives impression loss, which Google's documentation doesn't say.

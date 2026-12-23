# google-ads-dist

Google Ads app campaigns in Bob, the small way: the plugin pulls data and gives the agent a library (`gads`) to read
it with; the agent answers each question by writing a short script. Changes to bids, budgets, ad text and ad images go
live after a person approves them.

The same account works with google-ads too: this plugin has its own accounts, sign-ins and data folder.

## Commands

| Command | What it does |
|---|---|
| `fetch` | Pull a dataset (or `--all`) for the account with your own Google sign-in |
| `check-config` | Is the account ready: settings, sign-in, what is pulled |
| `script --file <py>` | Run the agent's script; show the tables it hands to `gads.output` after the checks |
| `bid-budget-propose --changes <csv or json>` | Save bid and budget changes as a proposal to approve |
| `bid-budget-apply` | Make an approved bid and budget proposal live (only through `bob_make_live`) |
| `ads-propose --changes <csv or json> [--images <file>]...` | Save edits to ads' headlines, descriptions, images and videos (add, replace, take out) as one proposal; checks Google's rules and the account's, then Google checks it |
| `ads-apply` | Make an approved ads proposal live (only through `bob_make_live`) |
| `campaign-propose --plan <json> [--images <file>]...` | Save new campaigns, new ad groups and changes to campaigns and ad groups as one proposal; Google checks it |
| `campaign-apply` | Make an approved campaign proposal live, one campaign at a time (only through `bob_make_live`) |
| `image-set --assets <ids>` | Download chosen ad images as an image set, for a plugin that makes images |

## The checks on every script

- **Totals add up:** each cost, clicks, impressions, installs or conversions column of a whole breakdown equals the
  data's total for a period it loaded; a part (`part=True`) is no more than it.
- **Ratios recomputed:** each CPA, CPI, CPC, CPM, CTR, CTI or conversion rate is worked out again from its row's
  totals.
- **Data through the library:** reading the pulled files directly is refused, so every read gets one row per day and
  no overlap. `load` stops on a missing day.

## Setting up

The Admin adds each Google Ads account (10-digit customer ID) on the client's PLUGINS → google-ads-dist page and
fills in Google's OAuth client and developer token once. Each person signs in with Google.

## Tests

`python -m unittest discover -s tests -t .`: made-up data, no keys, no network. The skill's example scripts run in
them too.

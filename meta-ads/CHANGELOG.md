# Changelog

Each version's changes, newest first. The Admin reads this before approving an update.

## 6

- New: `script --file <it>.py` runs a Python script on the reports `report` saved, with the `meta` library
  (`reports`, `load`, `totals`, `add_ratios`, `output`). A table is shown only after its checks: measures that add up
  total a loaded report's own (or no more, for a part), ratios are worked out again from totals, and reach and
  frequency are as Meta gave them. It needs no token and no network. `examples/by_campaign.py` runs as it is.
- `change-propose --changes` also takes a table a script saved (CSV): one change a row, with tool, args (JSON) and
  rationale columns; its other columns are left out.
- pandas (2.3.3) is now one of the plugin's pinned libraries.

## 5

- Uses every tool Meta's server has, with no list of them kept here, so one Meta adds works without an update. A tool
  runs directly only when Meta labels it read-only or its name says it reads, and never when its name has a word for a
  change; anything else goes through `change-propose` and an approval.
- Reads the ad account's change history (`ads_account_get_activity_logs`), which the fixed list used to hide: what was
  changed, when and by whom, in Ads Manager too.
- `tools` prints a line for every tool and whether it reads or changes; `tools --tool <name>` gives its arguments.
- **For the Admin:** more can now be changed once a person approves it, deletions included, and the proposal says what is
  deleted. A change to a catalog, pixel, custom audience or other thing Bob can't check is the account's is refused.

## 4

- Makes changes, through Meta's own MCP tools: update or turn on campaigns, ad sets and ads, and create campaigns, ad
  sets, ads, creatives, custom audiences and boosted Instagram posts. `change-propose` checks and saves them as one
  proposal; `change-apply` makes the approved one live, with a receipt for each change.
- `tools --changes` lists those tools with their arguments as Meta has them today. `call` still only reads.
- Not included: changing, filling or deleting an existing custom audience.
- **For the Admin:** to make changes, the token needs `ads_management` and campaign management on the ad accounts. A
  read-only token keeps working for reports.
- Contract ver_1.3: `run.py`, pinned libraries, each command's options described.

## 3

- Declares `pyyaml`, which it used to take from Bob. The code is unchanged.

## 2

- Moved out of Bob into its own folder of `bobTheOs-plugins`; the code is unchanged. Carries its own tests.
- Declares `httpx`, which it used to take from Bob.

## 1

- Meta Ads inside Bob.

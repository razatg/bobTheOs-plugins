# Changelog

Each version's changes, newest first. The Admin reads this before approving an update.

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

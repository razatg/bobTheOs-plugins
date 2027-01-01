# Changelog

## 7

- `fetch` says data already pulled is current (`current (pulled 2027-01-01 12:27; nothing made live since)`), not
  "--again pulls it anew": agents read the hint as an invitation and pulled everything again for a follow-up that
  only reshaped a result. `fetch` already pulls again what a change made live has made stale. `--again` is for when
  the person says the numbers changed.

## 6

- The methods are in `references/methods.md`, taken from the google-ads plugin's: which creatives to change (and which
  data to get for it: one row per asset for the period, not every asset every day), how to write new text (never
  reuse text already GOOD or BEST in the ad group), why a number moved (get each step's data when you reach it, and
  what to say), and the two ways to compare weeks.
- The examples only show how to call the library. `copy_candidates.py`, `poor_creatives.py` and `weekly_brief.py` are
  gone: they held methods, one of them wrong (it paired LOW text with the ad group's BEST text) and all needing pulls
  larger than their question.
- `bid_recommendations.py` runs the whole bid and budget method: it holds instead of raising when post-install
  conversion fell over 5%, and flags a CPA above the account's `cac_ceiling`.
- The skill: decide what the question needs before pulling; `fetch --all` only when it needs everything. Follow the
  methods, or propose a better one out loud.

## 5

- `fetch --gaql <name>.sql`: pull with your own Google Ads query, so Google filters the data and only what the
  question needs comes back (LOW text with enough impressions, not every asset every day). It runs only if it is one
  SELECT from a resource the plugin's queries read, names every column, and takes its dates from `--from`/`--to`. At
  most 100,000 rows; past that nothing is kept. Its name becomes a dataset `load()` reads, with the checks.
- `script --file copy_candidates.py` runs one of the plugin's examples as it is, by name or by its path in the plugin.
- A failed pull says why: a query stopped before it finished (most often out of memory) says so, and Google's own
  error is shown without its progress lines.
- The skill: have the script that found the ads output the edits table, and pass its saved CSV to `ads-propose`, so
  ids and old text are never retyped.
- pandas 2.3.3 (was 2.3.2): it has a ready-made build for Python 3.14, where 2.3.2 had to be compiled and crashed.

## 4

- An ad edit sends Google only the parts it changes: a description edit leaves the ad's headlines, images and videos
  as they are. Rewriting every part of hundreds of ads at once made Google refuse them all as conflicting
  (CONCURRENT_MODIFICATION).
- `ads-propose` needs only today's pull of what the edits touch (a text edit needs no image or video pull), and
  `campaign-propose` needs `ad_group_inventory` only when the plan adds or changes an ad group. When pulls are
  missing, one message names them all.
- Every apply step (ads, campaigns, bids and budgets) sends changes in batches of 100, one after another, and sends
  again, waiting 2, 4 then 8 seconds, what Google refuses with an error that says to try again. What it still
  refuses is marked failed, so approving the proposal again sends only that.

## 3

- New: `campaign-propose` and `campaign-apply`. New app campaigns, new ad groups in campaigns the account has (each
  with its ad), and changes to campaigns and ad groups: status, name, end date, locations, languages, conversion
  goals. Places and languages can be names. New ones start paused unless the plan says otherwise. One campaign is
  one request: all of it goes in or none of it.
- `ads-propose` and `ads-apply` take the place of ad-text-* and ad-images-*: one proposal for any edit to an ad's
  headlines, descriptions, images and videos. Videos are YouTube links.
- Images come from anywhere the person gives them: image files, a creative or image set (accepted now), https links
  or the account's assets. Each new line, image and video says whether the person gave it, the agent wrote it or a
  plugin made it, and the proposal shows it.
- Google checks every ads and campaign proposal (validate_only) before it is saved, so nothing is approved that
  Google would refuse. These two commands need the person's own sign-in, as fetch does.
- New datasets: campaign_setup, campaign_targeting, ad_group_inventory, creative_video_inventory. A pull of the
  account as it is now counts as stale once a change goes live, so the next fetch pulls it again.

## 2

- New: `named(table, "Mumbai", "Kochi")` finds rows by campaign, ad group or asset name. It finds text between
  underscores, which a whole-word search misses, lists the names it matched, and stops with close spellings when it
  finds none.
- A table with no rows says to check the filter. A follow-up about other names or dates is worked out again.
- Commands, datasets and everything that makes changes live stay as they are.

## 1

- First release: google-ads distilled. Commands `fetch`, `check-config`, `script`, `image-set`, and a propose
  and apply for each of bid-budget, ad-text and ad-images; the `gads` library (load, latest, inventory, periods,
  totals and ratios, output with its checks); one skill with six example scripts.
- Ad text and images take any edit (add, replace, take out) and check only Google's rules and the account's, not a
  way of choosing what to change. New images come from a creative file, such as Creative Studio makes.
- A proposal names its kind, and only that kind's apply makes it live.
- Not carried over: google-ads' banner design guide (the agent writes the brief), and metric values for decision
  reviews.

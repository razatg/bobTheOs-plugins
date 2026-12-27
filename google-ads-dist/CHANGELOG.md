# Changelog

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

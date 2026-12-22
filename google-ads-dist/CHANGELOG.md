# Changelog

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

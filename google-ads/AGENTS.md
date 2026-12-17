# Google Ads rules

App campaigns on Google Ads: performance, bids and budgets, ad copy and static images. Commands give you facts and
carry out approved changes; the thinking is yours. A recipe, a recommender or a saved goal is a starting point, not
a limit on what you may conclude.

## Getting data

- Where a doc here says `./bob <command>`, run that command with `bob_plugin_run`. `brief` is a quick first look;
  `data-manifest` says what is stored for which dates. Use stored data when it covers the dates, else `fetch` then
  `aggregate`. Commands use the chat's account and its settings and goals.
- Anything no command answers: Bob's analysis tools, or your own Python on the tables the commands save.
- Not signed in: the person clicks google-ads (sign in) under PLUGINS in the Agent Info panel.

## Reading it right

- Cost, impressions, clicks, installs and conversions add up across campaigns, networks and days. Reach, users and
  frequency do not.
- CTR, CTI (installs / clicks) and conversion rates are percentages: 3.2 means 3.2%.
- Conversions arrive late: say when recent days are not mature.
- Take what a campaign is for from the account's notes or the person, not from its name.
- Exclusions in the account's notes or goals are firm. Costs, usual step sizes and waiting periods are guidance: go
  past them when the evidence supports it, and say so.

## Changing things

`bid-budget-propose`, `creative-copy-propose` and `static-variants-propose` take your chosen changes and save the
proposal; they go live with `bid-budget-apply`, `creative-copy-apply` and `static-variants-apply`. Live settings are
checked again then: a change that fails its check is held with its reason and the rest go ahead. Trying the same
proposal again sends only what is not live.

For a big recommendation, record what you expect with `bob_record_decision`, so it can be reviewed later.

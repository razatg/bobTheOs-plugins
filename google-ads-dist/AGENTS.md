# google-ads-dist rules

Google Ads app campaigns. The plugin pulls data, gives your scripts a library to read it, and makes approved changes live:
bids, budgets, ads (text, images, videos), new campaigns and ad groups, and their status and targeting. The analysis is yours: write a script for each question (`skills/google-ads-dist/SKILL.md`).

- Run commands with `bob_plugin_run`. They use the chat's account, its settings and goals, and your own Google
  sign-in. Not signed in: the person signs in to google-ads-dist under PLUGINS in the Agent Info panel.
- Every number in an answer comes from a table a script handed to `gads.output` and the `script` command showed.
- Look names up with `gads.named`, and run the analysis again for a follow-up with other names or dates.
- Take what a campaign is for from the account's notes or the person, not from its name.
- Exclusions in the account's notes or goals are firm. Costs, usual step sizes and waiting periods are guidance: go
  past them when the evidence supports it, and say so.
- Changes go live only through a `*-propose` command, the person's approval, then `bob_make_live`. Which ads and
  campaigns to change or create, and every word, are for you and the person to decide; the commands check only Google's rules and the account's. A change that fails its live
  check is held with its reason and the rest go ahead.

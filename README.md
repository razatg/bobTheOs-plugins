# bobTheOs-plugins

Plugins for Bob (`razatg/bobTheOs`), one folder each. Bob takes a plugin from a link to its folder at one
commit, for example `https://github.com/razatg/bobTheOs-plugins/tree/google-ads/v2/google-ads`, and the Admin
approves it before anyone can use it.

| Folder | What it does |
|---|---|
| `google-ads/` | Google Ads app-campaign analysis, proposals, and approved changes |
| `google-ads-dist/` | Google Ads, the small way: data, a library for the agent's own scripts, approved bid and budget changes |
| `meta-ads/` | Meta ads through Meta's MCP server: reporting, and approved changes |
| `dv-360/` | Display & Video 360: data and a library for the agent's own scripts on delivery, budgets, YouTube by hour, impression loss and reach |
| `creative-studio/` | Images and videos with Gemini, from briefs or handed-over image sets |

To add or change a plugin, and what a plugin folder holds and what each thing is called: [BUILDING.md](BUILDING.md),
checked by `python3 layout_check.py <folder>`.

Every plugin follows Bob's plugin contract (`contract/ver_1.1.md` in Bob's repository). The check in
`.github/workflows/bob.yml` runs Bob's own check on each plugin on every push. Tag releases per plugin:
`google-ads/v2`.

# meta-ads — a Bob plugin

Meta (Facebook and Instagram) ads for Bob, through Meta's hosted MCP server (`mcp.facebook.com`): reports, and changes
that go live after approval. It is a thin layer: Meta's tools take their own arguments, read from the server on every
run, and the plugin adds the account's rules, the proposal and the receipts (`tools/changes.py`, `apply/`). The
Admin enters the client's Meta token on the plugin's page; nothing secret is in this folder. What every
`package.yaml` field means: `contract/` in Bob's repository.

Check it: `python -m unittest discover -s tests -t .`

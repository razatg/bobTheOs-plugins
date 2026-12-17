---
name: bob-creative-copy
description: Use when the user asks to review or replace LOW-performing text asset copy in Google App Campaigns.
---

# Ad copy

1. **Data.** `creative_headline_period` and `creative_description_period` for the last 15 days unless the person
   says otherwise: check `data-manifest`, `fetch` what is missing, then `aggregate --grain creative_period --source
   <query>` for each.
2. **Candidates.** `suggest-creative-copy` lists the LOW text assets that also trail their campaign, numbered, with
   the BEST and GOOD ones beside them and a prompt file per 25. No candidates is an answer too; if the person asked
   something broader, look at the rest of the evidence.
3. **Write.** One replacement per number, from that asset's own evidence: [copy rules](references/copy-rules.md).
   Headline 30 characters, description 90. Keep place names, protected names and true offers. For a long list, work
   through the prompt files one at a time or hand them to a subagent, and check you have every number.
4. **Propose.** `creative-copy-propose --changes '[{"id": 7, "text": "New headline"}]'` (or a JSON file). Give only
   the ones chosen. Rows it refuses come back with the reason; fix and run again.
5. Show current text, new text and why, and make it live once approved.

Asked for a CSV of the review, give every row its campaign, ad group, field, text now, new text, reason and metric.

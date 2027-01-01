"""The newest saved report by day or ad set, added up by campaign: spend, installs and cost per install.
Run `report --level adset --period "last week"` (or --by day) first."""

from meta import load, output, reports, totals

saved = reports()
finer = saved[saved["level"].isin(["adset", "ad"]) | (saved["by"] != "total")]
if finer.empty:
    raise SystemExit("no ad set, ad or daily report saved: run report --level adset first")
newest = finer.iloc[0]
rows = load(newest["file"])
table = totals(rows, by=["campaign_name"] if "campaign_name" in rows.columns else ["name"])
output(table.sort_values("amount_spent", ascending=False),
       f"By campaign, {newest['start']} to {newest['end']} ({newest['file']})")

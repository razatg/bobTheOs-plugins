"""`bid-budget-propose`: bid and budget changes as a proposal to approve, however they were worked out (usually by a script).
It fills in campaign names and current values from today's pull, leaves out rows that change nothing, and runs the
same checks the apply step runs on the live account, so a problem shows now. It changes nothing in Google Ads."""

from __future__ import annotations

import math

from apply.guards import CampaignState, validate_plan
from gads import account
from gads.data import LoadError, latest
from gads.paths import today

from .errors import die
from .given import given
from .handover import hand_over, table

FIELDS = ("target_cpa", "daily_budget")
COLUMNS = {"campaign_name": "Campaign", "current_target_cpa": "Target CPA now", "proposed_target_cpa": "New target CPA",
           "current_daily_budget": "Daily budget now", "proposed_daily_budget": "New daily budget", "rationale": "Why"}
WANTED = ("each change needs campaign_id (or its exact campaign_name) and target_cpa and/or daily_budget: the new "
          "values, in the account's currency; rationale is optional")
SHOWN = 40


def bid_budget_propose(args) -> None:
    try:
        rows = latest("bid_budget_inputs").to_dict("records")
    except LoadError as exc:
        die(str(exc))
    campaigns = {str(row["campaign_id"]): row for row in rows}
    found = [_change(row, campaigns, args.rationale) for row in given(args.changes, WANTED)]
    changes = [change for change in found if any(f"proposed_{field}" in change for field in FIELDS)]
    if not changes:
        die("no change differs from the current bids and budgets; nothing to propose")
    plan = {"kind": "bid-budget", "customer_id": account.customer_id(), "changes": changes}
    _check(plan, campaigns)
    lines = [f"{len(changes)} campaigns change; {len(found) - len(changes)} already have these values and are left out.",
             "Current values are from today's pull; Bob checks the live ones again before sending.", *_totals(changes)]
    hand_over("proposal", f"Bid and budget changes for {len(changes)} campaigns",
              "\n\n".join([*lines, table(changes, COLUMNS)]), proposal=plan)
    more = [f"and {len(changes) - SHOWN} more in the saved proposal"] if len(changes) > SHOWN else []
    print("\n\n".join([*lines, table(changes[:SHOWN], COLUMNS), *more]))


def _campaign(row: dict, campaigns: dict[str, dict]) -> dict:
    if row.get("campaign_id"):
        campaign = campaigns.get(str(row["campaign_id"]).replace("-", "").strip())
    else:
        named = [item for item in campaigns.values() if item["campaign_name"] == row.get("campaign_name")]
        campaign = named[0] if len(named) == 1 else None
    if campaign is None:
        die(f"{row.get('campaign_id') or row.get('campaign_name') or row} is not one enabled app campaign of this "
            f"account; {WANTED}")
    return campaign


def _change(row: dict, campaigns: dict[str, dict], rationale: str) -> dict:
    """One change, its campaign and current values filled in from today's pull."""
    campaign = _campaign(row, campaigns)
    change = {"campaign_id": str(campaign["campaign_id"]), "campaign_name": campaign["campaign_name"],
              "rationale": str(row.get("rationale") or rationale or "")}
    for field in FIELDS:
        given = row.get(f"proposed_{field}", row.get(field))
        if given in (None, ""):
            continue
        proposed = _number(given)
        if not math.isfinite(proposed) or proposed <= 0:
            die(f"{campaign['campaign_name']}: the new {field} must be a number above 0, not {given!r}")
        current = round(_number(campaign.get(field)), 2)
        if round(proposed, 2) != current:
            change.update({f"current_{field}": current, f"proposed_{field}": round(proposed, 2)})
    if "proposed_daily_budget" in change:
        change["campaign_budget_id"] = str(campaign["campaign_budget_id"])
    return change


def _check(plan: dict, campaigns: dict[str, dict]) -> None:
    profile = account.profile()
    states = {cid: CampaignState(cid, str(row.get("campaign_status", "ENABLED")).upper() == "ENABLED",
                                 _number(row.get("target_cpa")), _number(row.get("daily_budget")), None, None, None,
                                 str(row.get("campaign_budget_id", ""))) for cid, row in campaigns.items()}
    try:
        verdicts = validate_plan(plan, profile, states, on_date=today(), permission="read_write")
    except ValueError as exc:
        die(str(exc))
    names = {change["campaign_id"]: change["campaign_name"] for change in plan["changes"]}
    blocked = [f"{names[verdict.campaign_id]}: {'; '.join(verdict.reasons)}" for verdict in verdicts if not verdict.allowed]
    if blocked:
        die("nothing was saved; these could not go live:\n" + "\n".join(blocked))
    unusual = sum(bool(verdict.warnings) for verdict in verdicts)
    if unusual:
        print(f"Worth telling the user: {unusual} changes are larger than the account's usual "
              f"{profile.get('bid_budget_change_pct', 10)}% step.\n")


def _totals(changes: list[dict]) -> list[str]:
    budgets = [change for change in changes if "proposed_daily_budget" in change]
    if not budgets:
        return []
    before, after = (sum(change[f"{when}_daily_budget"] for change in budgets) for when in ("current", "proposed"))
    return [f"Daily budget of the {len(budgets)} campaigns whose budget changes: {before:,.2f} to {after:,.2f}."]


def _number(value) -> float:
    try:
        return float(str(value).replace(",", "")) if value not in (None, "") else 0.0
    except ValueError:
        return math.nan

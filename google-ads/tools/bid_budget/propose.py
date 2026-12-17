"""Bid and budget changes as a proposal to approve: whatever changes were chosen, however they were worked out."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

from ...apply.guards import CampaignState, validate_plan
from ..platform.core import die, find_newest_raw_for_customer, load_profile, number, today
from ..platform.handover import hand_over, table
from ..platform.presentation import read_csv

FIELDS = ("target_cpa", "daily_budget")
COLUMNS = {"campaign_name": "Campaign", "current_target_cpa": "Target CPA now", "proposed_target_cpa": "New target CPA",
           "current_daily_budget": "Daily budget now", "proposed_daily_budget": "New daily budget", "rationale": "Why"}
WANTED = ("each change needs campaign_id (or its exact campaign_name) and target_cpa and/or daily_budget: the new "
          "values, in the account's currency; rationale is optional")
SHOWN = 40


def bid_budget_propose(args: argparse.Namespace) -> None:
    profile = load_profile(required=True)
    account = str(profile["google_ads_customer_id"]).replace("-", "")
    source = find_newest_raw_for_customer("bid_budget_inputs", account)
    if not source:
        die("today's bids and budgets are not pulled yet: run fetch --query bid_budget_inputs, then this again")
    campaigns = {str(row["campaign_id"]): row for row in read_csv(source)}
    found = [_change(row, campaigns, args.rationale) for row in _given(args.changes)]
    changes = [change for change in found if _moves(change)]
    if not changes:
        die("no change differs from the current bids and budgets; nothing to propose")
    plan = {"customer_id": account, "changes": changes}
    _check(plan, profile, campaigns)
    lines = [f"{len(changes)} campaigns change; {len(found) - len(changes)} already have these values and are left out.",
             f"Current values are from the pull {source.name}; Bob checks the live ones again before sending.", *_totals(changes)]
    hand_over("proposal", f"Bid and budget changes for {len(changes)} campaigns", "\n\n".join([*lines, table(changes, COLUMNS)]),
              proposal=plan)
    more = [f"and {len(changes) - SHOWN} more in the saved proposal"] if len(changes) > SHOWN else []
    print("\n\n".join([*lines, table(changes[:SHOWN], COLUMNS), *more]))


def _given(value: str) -> list[dict]:
    """The chosen changes: a CSV or JSON file, or JSON itself."""
    text = value.strip()
    path = None if text.startswith(("[", "{")) else Path(text).expanduser()
    if path and not path.is_file():
        die(f"{value} is neither a file in this conversation nor JSON; {WANTED}")
    if path and path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as file:
            rows = list(csv.DictReader(file))
    else:
        try:
            rows = json.loads(path.read_text() if path else text)
        except ValueError as exc:
            die(f"the changes are not valid JSON: {exc}")
        rows = rows.get("changes") if isinstance(rows, dict) else rows
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        die(f"no changes given; {WANTED}")
    return rows


def _change(row: dict, campaigns: dict[str, dict], rationale: str) -> dict:
    """One change, its campaign and current values filled in from today's inputs."""
    campaign = campaigns.get(str(row.get("campaign_id") or "").replace("-", "").strip())
    if not row.get("campaign_id"):
        named = [item for item in campaigns.values() if item["campaign_name"] == row.get("campaign_name")]
        campaign = named[0] if len(named) == 1 else None
    if campaign is None:
        die(f"{row.get('campaign_id') or row.get('campaign_name') or row} is not one enabled app campaign of this "
            f"account; {WANTED}")
    change = {"campaign_id": str(campaign["campaign_id"]), "campaign_name": campaign["campaign_name"],
              "rationale": str(row.get("rationale") or rationale or "")}
    for field in FIELDS:
        given = row.get(f"proposed_{field}", row.get(field))
        if given in (None, ""):
            continue
        try:
            proposed = float(str(given).replace(",", ""))
        except ValueError:
            proposed = math.nan
        if not math.isfinite(proposed) or proposed <= 0:
            die(f"{campaign['campaign_name']}: the new {field} must be a number above 0, not {given!r}")
        current = round(number(campaign.get(field)), 2)
        if round(proposed, 2) != current:
            change.update({f"current_{field}": current, f"proposed_{field}": round(proposed, 2)})
    if "proposed_daily_budget" in change:
        change["campaign_budget_id"] = str(campaign["campaign_budget_id"])
    return change


def _moves(change: dict) -> bool:
    return any(f"proposed_{field}" in change for field in FIELDS)


def _check(plan: dict, profile: dict, campaigns: dict[str, dict]) -> None:
    """The same checks Bob's apply step makes on the live account, on today's inputs, so a problem shows now."""
    states = {cid: CampaignState(cid, str(row.get("campaign_status", "ENABLED")).upper() == "ENABLED",
                                 number(row.get("target_cpa")), number(row.get("daily_budget")), None, None, None,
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

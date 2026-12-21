"""`ad-text-propose`: headline and description edits as a proposal to approve. Each row adds, replaces or takes out
one text of one ad; which ones, and the words, are the agent's and the person's. This fills in each ad's campaign
and ad group from today's creative_text_inventory pull and checks the edits with the apply step's own rules
(apply/ad_text.py): Google's limits, the account's protected names and excluded campaigns. One failing edit saves
nothing. It changes nothing in Google Ads."""

from __future__ import annotations

from collections import defaultdict

from apply.ad_text import ACTIONS, LIMITS, edit, rule_errors
from gads import account
from gads.data import LoadError, latest

from .errors import die
from .edits import checked, stop_if, summary
from .given import given
from .handover import hand_over, table

INVENTORY = "creative_text_inventory"
WANTED = ("each edit needs ad_id, field_type (HEADLINE or DESCRIPTION), old_text and new_text: old_text empty adds "
          "new_text, new_text empty takes old_text out, both replace; rationale is optional")
COLUMNS = {"campaign_name": "Campaign", "ad_group_name": "Ad group", "ad_id": "Ad", "field_type": "Field",
           "action": "Edit", "old_text": "Text now", "new_text": "New text", "rationale": "Why"}
SHOWN = 40


def ad_text_propose(args) -> None:
    try:
        ads = _ads(latest(INVENTORY).to_dict("records"))
    except LoadError as exc:
        die(str(exc))
    goals = account.profile().get("goals", {})
    protected = [str(name) for name in goals.get("protected_names", [])]
    excluded = {str(item) for item in goals.get("excluded_entities", [])}
    edits = []
    for row in given(args.changes, WANTED):
        change = _change(row, args.rationale)
        edits.append((change, rule_errors(change, protected) if change["action"] else
                      ["old_text and new_text are both empty"]))
    changes, problems = checked(edits, ads, excluded, INVENTORY)
    stop_if(problems + _after(changes, ads))
    lines = summary(changes, "text")
    hand_over("proposal", f"Ad text: {len(changes)} edits", "\n\n".join([*lines, table(changes, COLUMNS)]),
              proposal={"kind": "ad-text", "customer_id": account.customer_id(), "changes": changes})
    more = [f"and {len(changes) - SHOWN} more in the saved proposal"] if len(changes) > SHOWN else []
    print("\n\n".join([*lines, table(changes[:SHOWN], COLUMNS), *more]))


def _ads(rows: list[dict]) -> dict[str, dict]:
    """Each ad in today's pull: where it is and its text."""
    ads: dict[str, dict] = {}
    for row in rows:
        ad = ads.setdefault(str(row["ad_id"]), {
            "campaign_id": str(row["campaign_id"]), "campaign_name": row["campaign_name"],
            "ad_group_id": str(row["ad_group_id"]), "ad_group_name": row["ad_group_name"],
            "enabled": row["ad_status"] == "ENABLED", "texts": defaultdict(list)})
        ad["texts"][row["field_type"]].append(str(row["asset_text"]))
    return ads


def _change(row: dict, rationale: str) -> dict:
    old, new = (str(row.get(key) or "") for key in ("old_text", "new_text"))
    action = "replace" if old and new else "add" if new else "remove" if old else ""
    return {"ad_id": str(row.get("ad_id") or "").replace("-", "").strip(),
            "field_type": str(row.get("field_type") or "").strip().upper(), "action": action,
            "old_text": old, "new_text": new, "rationale": str(row.get("rationale") or rationale or "")}


def _after(changes: list[dict], ads: dict[str, dict]) -> list[str]:
    """Each ad's text after all its edits, checked as one."""
    problems = []
    for ad_id in sorted({change["ad_id"] for change in changes if change["ad_id"] in ads}):
        mine = [change for change in changes if change["ad_id"] == ad_id and change["field_type"] in LIMITS
                and change["action"] in ACTIONS]
        _, errors = edit(ads[ad_id]["texts"], mine)
        problems += [f"ad {ad_id}: {error}" for error in errors]
    return problems

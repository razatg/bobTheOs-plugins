"""`python -m apply change`: make one approved Meta proposal live, inside Bob's plugin sandbox.

Bob's kernel has already checked the approval and the person's READ & WRITE access. The proposal (BOB_PROPOSAL_FILE)
is a list of calls of Meta's own MCP tools. Each one not live yet is checked again on the live account before anything
is sent; then they are sent one at a time, in order, since Meta takes no all-or-none request.

result.json (BOB_RESULT_DIR) is written before each call and after it. A call with no clear answer stays "pending",
which Bob records as unknown, and nothing is sent after it. A retry sends only what isn't live, using the ids an
earlier attempt made.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from collections.abc import Mapping
from pathlib import Path

import changes as rules
from meta_ads import MetaAds, MetaError, UnclearError

LIVE = "ok"


class Report:
    """result.json for Bob's kernel."""

    def __init__(self, folder: str):
        self.path = Path(folder) / "result.json" if folder else None

    def write(self, receipts: dict[int, dict], complete: bool = False) -> None:
        if not self.path:
            return
        temp = self.path.with_name(self.path.name + ".tmp")
        temp.write_text(json.dumps({"receipts": [receipts[number] for number in sorted(receipts)],
                                    "complete": complete, "summary": summary(receipts)}, indent=2))
        os.replace(temp, self.path)


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None, transport=None) -> int:
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(prog="python -m apply")
    parser.add_argument("kind", choices=["change"])
    parser.parse_args(argv)
    client = None
    try:
        plan = json.loads(Path(env["BOB_PROPOSAL_FILE"]).read_text())
        account = rules.account_number(env.get("BOB_RESOURCE_ID"))
        if plan.get("kind") != "change":
            raise rules.ChangeError(f"this is a {plan.get('kind') or 'unnamed'} proposal, not a meta-ads change")
        if rules.account_number(plan.get("ad_account_id")) != account:
            raise rules.ChangeError("the proposal belongs to a different Meta ad account")
        client = MetaAds(env.get("META_ACCESS_TOKEN", ""), transport=transport)
        client.start()
        checker = rules.Checker(client, account, json.loads(env.get("BOB_GOALS") or "{}"))
        receipts, ready = _check(checker, plan)
    except (MetaError, rules.ChangeError, KeyError, ValueError) as exc:
        print(f"nothing was sent: {exc}", file=sys.stderr)
        if client:
            client.close()
        return 2
    report = Report(env.get("BOB_RESULT_DIR", ""))
    try:
        _send_all(client, checker, ready, receipts, report)
    finally:
        client.close()
    complete = all(receipt["status"] == LIVE for receipt in receipts.values())
    report.write(receipts, complete)
    print(summary(receipts))
    return 0 if complete else 2


def _check(checker: rules.Checker, plan: dict) -> tuple[dict[int, dict], dict[int, dict]]:
    """A receipt for every change, and the changes that may be sent now."""
    changes = dict(enumerate(plan["changes"], 1))
    receipts = {number: {"change_index": number, "tool": change["tool"], "what": rules.what(change),
                         "status": "not_sent"} for number, change in changes.items()}
    receipts.update({int(item["change_index"]): dict(item) for item in plan.get("apply_results") or []
                     if item.get("status") == LIVE})
    waiting = {number: change for number, change in changes.items() if receipts[number]["status"] != LIVE}
    if not waiting:
        raise rules.ChangeError("no change in the proposal is waiting to go live")
    # what an earlier attempt of this proposal already changed is expected to have moved
    ours = {entity for number, change in changes.items() if number not in waiting for entity in change["entities"]}
    ready = {}
    for number, change in waiting.items():
        now, problems = checker.check(number, change, plan["changes"])
        problems += rules.moved(change, {entity: row for entity, row in now.items() if entity not in ours})
        if problems:
            receipts[number].update(status="held", error="; ".join(problems))
        else:
            ready[number] = change
    return receipts, ready


def _send_all(client: MetaAds, checker: rules.Checker, ready: dict[int, dict], receipts: dict[int, dict],
              report: Report) -> None:
    report.write(receipts)
    for number, change in ready.items():
        made = {n: receipt["id"] for n, receipt in receipts.items() if receipt["status"] == LIVE and receipt.get("id")}
        missing = [str(n) for n in rules.references(change["args"]) if n not in made]
        if missing:
            receipts[number]["error"] = f"it needs the id change {', '.join(missing)} makes, and there is none"
            continue
        args = rules.resolved(change["args"], made, checker.schema(change["tool"]))
        receipts[number]["status"] = "pending"
        report.write(receipts)
        _send(client, change["tool"], args, receipts[number])
        report.write(receipts)
        if receipts[number]["status"] == "pending":
            return


def _send(client: MetaAds, tool: str, args: dict, receipt: dict) -> None:
    try:
        answer = client.change(tool, args)
    except UnclearError as exc:
        receipt["error"] = f"Meta gave no clear answer; check it in Ads Manager: {exc}"
        return
    except MetaError as exc:
        receipt.update(status="error", error=str(exc))
        return
    refused = rules.refusal(answer)
    if refused:
        receipt.update(status="error", error=refused)
        return
    receipt.update(status=LIVE, executed_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))
    if rules.creates(tool):
        receipt["id"] = rules.made_id(tool, args, answer)
        if not receipt["id"]:
            receipt["note"] = "Meta accepted it, but its answer has no id Bob can read"


def summary(receipts: dict[int, dict]) -> str:
    rows = [receipts[number] for number in sorted(receipts)]
    live = sum(row["status"] == LIVE for row in rows)
    return f"{live} of {len(rows)} changes live.\n\n" + rules.table(
        [{**row, "detail": row.get("error") or row.get("note")} for row in rows],
        {"change_index": "#", "what": "Change", "id": "New id", "status": "Status", "detail": "Detail"})

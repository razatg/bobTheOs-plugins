"""Proposing changes and making them live, against a fake Meta server that keeps what it is sent."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from apply.main import main as apply_main
from tests.test_meta_ads import FakeMeta, run


def tool(name, required=(), /, **properties):
    return {"name": name, "inputSchema": {"type": "object", "properties": properties, "required": list(required)}}


TEXT = {"type": "string"}
TOOLS = [
    tool("ads_get_ad_entities", ad_account_id=TEXT),
    tool("ads_update_entity", ["entity_id"], entity_id=TEXT, name=TEXT, status={"type": "string", "enum": ["ACTIVE", "PAUSED"]},
         daily_budget={"type": "integer", "description": "In paise"}, client_conversation_id=TEXT),
    tool("ads_activate_entity", ["entity_id"], entity_id=TEXT),
    tool("ads_create_campaign", ["ad_account_id", "name", "client_conversation_id"], ad_account_id=TEXT, name=TEXT),
    tool("ads_create_ad_set", ["campaign_id", "name"], campaign_id=TEXT, name=TEXT, targeting={"type": "object"}),
    tool("ads_delete_custom_audience", audience_id=TEXT)]


class Account:
    """One ad account's campaigns and ad sets, and Meta's tools that change them."""

    def __init__(self, **answers):
        self.rows = {"campaign": {"11": {"id": "11", "name": "Pune", "effective_status": "ACTIVE", "daily_budget": "500"}},
                     "adset": {"21": {"id": "21", "name": "Pune bikes", "campaign_id": "11", "effective_status": "PAUSED"}},
                     "ad": {}}
        self.sent = []
        self.server = FakeMeta(tools=TOOLS, answers={"ads_get_ad_entities": self.read, **{
            name: self.changing(name, answers.get(name, reply)) for name, reply in {
                "ads_update_entity": {"success": True}, "ads_activate_entity": {"success": True},
                "ads_create_campaign": {"campaign_id": "99"}, "ads_create_ad_set": {"ad_set": {"id": "98"}}}.items()}})

    def read(self, args):
        assert args["ad_account_id"] == "777"
        found = [self.rows[args["level"]][i] for i in args["object_ids"] if i in self.rows[args["level"]]]
        return {"structuredContent": {"ad_entities": json.dumps(found)}}

    def changing(self, name, reply):
        def answer(args):
            self.sent.append((name, {k: v for k, v in args.items() if k != "client_conversation_id"}))
            if isinstance(reply, Exception):
                raise reply
            return reply if "isError" in reply else {"structuredContent": reply}
        return answer


BUDGET = {"tool": "ads_update_entity", "args": {"entity_id": "11", "daily_budget": 60000}, "rationale": "more room"}
NEW = [{"tool": "ads_create_campaign", "args": {"name": "Nashik"}},
       {"tool": "ads_create_ad_set", "args": {"campaign_id": "$1.id", "name": "Bikes"}},
       {"tool": "ads_activate_entity", "args": {"entity_id": "$2.id"}}]


class ChangeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.result = self.folder / "result.json"
        self.env = {"BOB_RESOURCE_ID": "act_777", "BOB_RESULT_DIR": folder.name, "BOB_OUTPUT_DIR": folder.name}

    def propose(self, account, changes, **env):
        self.result.unlink(missing_ok=True)
        with mock.patch.dict(os.environ, {**self.env, **env}):
            return run(["change-propose", "--changes", json.dumps(changes)], account.server)

    def plan(self, changes):
        code, text = self.propose(Account(), changes)
        self.assertEqual(code, 0, text)
        return json.loads(self.result.read_text())["proposal"]

    def apply(self, account, plan, **env):
        self.result.unlink(missing_ok=True)
        path = self.folder / "plan.json"
        path.write_text(json.dumps(plan))
        errors = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
            code = apply_main(["change"], {**self.env, "META_ACCESS_TOKEN": "t", "BOB_PROPOSAL_FILE": str(path), **env},
                              httpx.MockTransport(account.server))
        found = json.loads(self.result.read_text()) if self.result.exists() else None
        return code, found, errors.getvalue()

    def refused(self, change, words, **env):
        account = Account()
        code, text = self.propose(account, change if isinstance(change, list) else [change], **env)
        self.assertEqual(code, 1, text)
        self.assertIn(words, text)
        self.assertEqual(account.sent, [])
        self.assertFalse(self.result.exists())

    # ---- proposing

    def test_a_proposal_shows_the_value_now_and_metas_unit_and_changes_nothing(self):
        account = Account()
        code, text = self.propose(account, [BUDGET])
        self.assertEqual(code, 0, text)
        self.assertEqual(account.sent, [])
        self.assertIn("| daily_budget | 60000 | In paise |", text)
        self.assertIn("Now, campaign 11: name Pune, effective_status ACTIVE, daily_budget 500", text)
        self.assertIn("Nothing here is set to turn on", text)
        found = json.loads(self.result.read_text())
        self.assertEqual((found["kind"], found["proposal"]["kind"]), ("proposal", "change"))

    def test_the_account_is_filled_in_and_what_turns_on_is_said(self):
        plan = self.plan(NEW)
        self.assertEqual(plan["changes"][0]["args"], {"ad_account_id": "777", "name": "Nashik"})
        _, text = self.propose(Account(), NEW)
        self.assertIn("can spend as soon as it goes live: #3", text)

    def test_metas_own_list_decides_the_arguments(self):
        self.refused({"tool": "ads_update_entity", "args": {"entity_id": "11", "budget": 1}}, "no argument budget")
        self.refused({"tool": "ads_update_entity", "args": {"daily_budget": 1}}, "Meta needs entity_id")
        self.refused({"tool": "ads_update_entity", "args": {"entity_id": "11", "daily_budget": "600"}}, "must be integer")
        self.refused({"tool": "ads_update_entity", "args": {"entity_id": "11", "status": "OFF"}}, "must be one of")
        self.refused({"tool": "ads_create_creative", "args": {}}, "doesn't offer this tool")

    def test_a_change_stays_in_the_chats_account_and_its_rules(self):
        self.refused({"tool": "ads_update_entity", "args": {"entity_id": "55", "name": "x"}}, "55 is not a campaign")
        self.refused({"tool": "ads_create_campaign", "args": {"ad_account_id": "act_5", "name": "x"}}, "another ad account")
        excluded = json.dumps({"excluded_entities": ["11"]})
        self.refused({"tool": "ads_activate_entity", "args": {"entity_id": "21"}}, "excluded", BOB_GOALS=excluded)
        self.refused({"tool": "ads_delete_custom_audience", "args": {"audience_id": "1"}}, "not a tool meta-ads")
        self.refused({"tool": "ads_get_ad_entities", "args": {}}, "not a tool meta-ads")

    def test_a_reference_must_be_to_an_earlier_change_that_creates(self):
        self.refused([NEW[1]], "$1.id must be an earlier change")
        self.refused([BUDGET, NEW[1]], "$1.id must be an earlier change")

    def test_tools_lists_the_ones_a_proposal_may_use(self):
        code, text = run(["tools", "--changes"], Account().server)
        self.assertEqual(code, 0, text)
        self.assertIn("ads_update_entity", text)
        self.assertNotIn("ads_delete_custom_audience", text)
        self.assertNotIn("ads_get_ad_entities", text)

    # ---- making live

    def test_an_approved_proposal_goes_live_in_order_with_the_ids_it_makes(self):
        account = Account()
        code, found, _ = self.apply(account, self.plan(NEW))
        self.assertEqual((code, found["complete"]), (0, True))
        self.assertEqual(account.sent, [("ads_create_campaign", {"ad_account_id": "777", "name": "Nashik"}),
                                        ("ads_create_ad_set", {"campaign_id": "99", "name": "Bikes"}),
                                        ("ads_activate_entity", {"entity_id": "98"})])
        self.assertEqual([r.get("id") for r in found["receipts"]], ["99", "98", None])

    def test_a_value_that_moved_is_held_and_the_rest_go_ahead(self):
        plan = self.plan([BUDGET, {"tool": "ads_update_entity", "args": {"entity_id": "21", "name": "Pune autos"}}])
        account = Account()
        account.rows["campaign"]["11"]["daily_budget"] = "900"
        code, found, _ = self.apply(account, plan)
        self.assertEqual((code, found["complete"]), (2, False))
        self.assertEqual([r["status"] for r in found["receipts"]], ["held", "ok"])
        self.assertIn("daily_budget was 500 when proposed and is 900 now", found["receipts"][0]["error"])

    def test_a_refusal_stops_only_what_needs_it_and_a_retry_does_the_rest_once(self):
        plan = self.plan([*NEW, BUDGET])
        account = Account(ads_create_ad_set={"isError": True, "content": [{"type": "text", "text": "Bad targeting"}]})
        _, found, _ = self.apply(account, plan)
        self.assertEqual([r["status"] for r in found["receipts"]], ["ok", "error", "not_sent", "ok"])
        self.assertIn("Bad targeting", found["receipts"][1]["error"])
        again = Account()
        again.rows["campaign"]["11"]["daily_budget"] = "600"        # moved by this proposal's first attempt
        code, found, _ = self.apply(again, {**plan, "apply_results": found["receipts"]})
        self.assertEqual((code, found["complete"]), (0, True))
        self.assertEqual([name for name, _ in again.sent], ["ads_create_ad_set", "ads_activate_entity"])
        self.assertEqual(again.sent[0][1]["campaign_id"], "99")

    def test_no_clear_answer_stops_there_and_stays_pending(self):
        account = Account(ads_create_campaign=httpx.ReadTimeout("slow"))
        code, found, _ = self.apply(account, self.plan([NEW[0], BUDGET]))
        self.assertEqual(code, 2)
        self.assertEqual([r["status"] for r in found["receipts"]], ["pending", "not_sent"])
        self.assertEqual(len(account.sent), 1)

    def test_another_accounts_or_kinds_proposal_is_refused(self):
        plan = self.plan([BUDGET])
        for changed, words in (({"ad_account_id": "5"}, "different Meta ad account"), ({"kind": "ads"}, "ads proposal")):
            account = Account()
            code, found, error = self.apply(account, {**plan, **changed})
            self.assertEqual((code, found, account.sent), (2, None, []))
            self.assertIn(words, error)


if __name__ == "__main__":
    unittest.main()

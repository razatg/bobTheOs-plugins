"""Any bid, budget or copy change the user chose becomes a proposal in one step, handed to Bob to save."""

import contextlib
import csv
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from google_ads.tools.bid_budget import propose
from google_ads.tools.creative_copy import apply as copy_apply

ACCOUNT = "1234567890"


class Proposals(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.result = self.root / "result"
        self.result.mkdir()
        environment = patch.dict(os.environ, {"BOB_RESOURCE_ID": ACCOUNT, "BOB_RESULT_DIR": str(self.result),
                                              "BOB_SETTINGS": '{"bid_budget_change_pct": 10}', "BOB_GOALS": "{}"})
        environment.start()
        self.addCleanup(environment.stop)

    def run_command(self, command, **args) -> tuple[str, dict | None]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                command(SimpleNamespace(**args))
            except SystemExit:
                self.assertFalse((self.result / "result.json").exists(), "a refused proposal must not be saved")
                return out.getvalue() + err.getvalue(), None
        return out.getvalue(), json.loads((self.result / "result.json").read_text())


class BidAndBudget(Proposals):
    def setUp(self):
        super().setUp()
        self.inputs = self.root / f"{ACCOUNT}_2026-12-01_2026-12-07_bid_budget_inputs.csv"
        rows = [{"customer_id": ACCOUNT, "campaign_id": str(i), "campaign_name": f"Campaign {i}",
                 "campaign_status": "ENABLED", "campaign_budget_id": str(100 + i), "target_cpa": 100,
                 "daily_budget": 1000} for i in range(1, 5)]
        with self.inputs.open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    def propose(self, changes: str, rationale: str = ""):
        with patch.object(propose, "find_newest_raw_for_customer", return_value=self.inputs):
            return self.run_command(propose.bid_budget_propose, changes=changes, rationale=rationale)

    def test_a_file_worked_out_in_the_chat_is_proposed_as_it_is(self):
        chosen = self.root / "chosen.csv"
        chosen.write_text("campaign_id,campaign_name,target_cpa,daily_budget,note\n"
                          "1,Campaign 1,130,1000,bid only\n2,Campaign 2,,2500,budget only\n"
                          '3,Campaign 3,90,"1,500",both\n4,Campaign 4,100,1000,as it is\n')
        output, saved = self.propose(str(chosen), "Scale in line with the target")
        changes = {change["campaign_id"]: change for change in saved["proposal"]["changes"]}
        self.assertEqual(set(changes), {"1", "2", "3"})
        self.assertEqual((changes["1"]["current_target_cpa"], changes["1"]["proposed_target_cpa"]), (100, 130))
        self.assertNotIn("proposed_daily_budget", changes["1"])
        self.assertNotIn("proposed_target_cpa", changes["2"])
        self.assertEqual((changes["3"]["proposed_daily_budget"], changes["3"]["campaign_budget_id"]), (1500, "103"))
        self.assertEqual(changes["2"]["rationale"], "Scale in line with the target")
        self.assertIn("3 campaigns change; 1 already have these values", output)
        self.assertIn("2,000.00 to 4,000.00", output)
        self.assertIn("larger than the account's usual 10% step", output)

    def test_json_with_either_name_for_the_new_value_works(self):
        _, saved = self.propose('[{"campaign_name": "Campaign 2", "proposed_target_cpa": 105, "rationale": "CPI fell"}]')
        self.assertEqual(saved["proposal"]["changes"][0], {
            "campaign_id": "2", "campaign_name": "Campaign 2", "rationale": "CPI fell",
            "current_target_cpa": 100, "proposed_target_cpa": 105})

    def test_what_cannot_go_live_is_said_now_and_nothing_is_saved(self):
        for changes, reason in (('[{"campaign_id": "9", "target_cpa": 5}]', "not one enabled app campaign"),
                                ('[{"campaign_id": "1", "target_cpa": -5}]', "must be a number above 0"),
                                ('[{"campaign_id": "1", "target_cpa": "nan"}]', "must be a number above 0"),
                                ('[{"campaign_id": "1", "target_cpa": 100}]', "nothing to propose"),
                                ('[{"campaign_id": "1", "target_cpa": 120}, {"campaign_id": "1", "target_cpa": 130}]',
                                 "duplicate campaign"),
                                ("no-such-file.csv", "neither a file")):
            with self.subTest(changes):
                output, saved = self.propose(changes)
                self.assertIsNone(saved)
                self.assertIn(reason, output)


class Copy(Proposals):
    def test_chosen_texts_become_a_proposal_from_the_newest_candidates(self):
        candidates = self.root / "creative-copy"
        candidates.mkdir()
        asset = {"campaign_name": "Campaign", "ad_group_id": "10", "ad_id": "20", "asset_id": "30",
                 "field_type": "HEADLINE", "current_text": "Old text"}
        (candidates / "creative-copy-2026-12-01.yaml").write_text(json.dumps({"customer_id": ACCOUNT, "changes": [asset]}))
        with patch.object(copy_apply, "STATE_ROOT", self.root):
            refused, saved = self.run_command(copy_apply.creative_copy_propose, plan=None,
                                              changes=json.dumps([{"id": 1, "text": "x" * 31}]))
            self.assertIsNone(saved)
            self.assertIn('"characters": 31', refused)
            _, saved = self.run_command(copy_apply.creative_copy_propose, plan=None,
                                        changes=json.dumps([{"id": 1, "text": "Book in a tap"}]))
        change = saved["proposal"]["changes"][0]
        self.assertEqual((change["asset_id"], change["suggested_text"], change["action"]), ("30", "Book in a tap", "replace"))


if __name__ == "__main__":
    unittest.main()

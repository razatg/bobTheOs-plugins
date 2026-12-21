"""Ad text: ad-text-propose takes any add, replace or take-out edit, checks only Google's and the account's rules,
and saves nothing if one edit fails; the apply step sends ad by ad and never resends what is live."""

import argparse
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from apply import ad_text
from apply.main import Report, main
from commands.errors import CommandError
from commands.text_propose import ad_text_propose
from tests.fake_google import FakeGoogle
from tests.helpers import ACCOUNT, Account


def text(ad, asset_id, words, label="GOOD", field="HEADLINE", campaign="1", group="10"):
    return {"customer_id": ACCOUNT, "campaign_id": campaign, "campaign_name": f"Campaign {campaign}",
            "ad_group_id": group, "ad_group_name": f"Group {group}", "ad_id": ad, "ad_status": "ENABLED",
            "asset_id": asset_id, "asset_text": words, "field_type": field, "performance_label": label}


LIVE = [text("100", "501", "Ride cheap with Bobcab", "LOW"), text("100", "502", "Book in seconds", "BEST"),
        text("100", "601", "Rides across the city, any time of day", "LOW", field="DESCRIPTION"),
        text("200", "502", "Book in seconds", "BEST"),
        text("200", "602", "Book a ride in seconds", field="DESCRIPTION")]


class Reports(Report):
    def __init__(self):
        super().__init__(None)
        self.written = []

    def write(self, receipts, complete=False, summary=""):
        self.written.append([dict(item) for item in receipts])


class ProposeTests(Account):
    def setUp(self):
        super().setUp()
        os.environ["BOB_GOALS"] = json.dumps({"protected_names": ["Bobcab"], "excluded_entities": ["9"]})
        self.result = Path(self.tmp.name) / "result"
        self.result.mkdir()
        os.environ["BOB_RESULT_DIR"] = str(self.result)
        self.addCleanup(os.environ.pop, "BOB_RESULT_DIR", None)

    def propose(self, edits, live=LIVE, run="20261216T070000"):
        self.pull("creative_text_inventory", "2026-12-09", "2026-12-15", live, run=run)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                ad_text_propose(argparse.Namespace(changes=json.dumps(edits), rationale="agreed"))
            except CommandError:
                return None, err.getvalue()
        return json.loads((self.result / "result.json").read_text())["proposal"], out.getvalue()

    def test_add_replace_and_take_out_are_all_edits(self):
        plan, said = self.propose([
            {"ad_id": "100", "field_type": "HEADLINE", "old_text": "Ride cheap with Bobcab", "new_text": "Bobcab from 49"},
            {"ad_id": "100", "field_type": "HEADLINE", "old_text": "", "new_text": "Book in seconds again"},
            {"ad_id": "200", "field_type": "HEADLINE", "old_text": "", "new_text": "Ride cheap with Bobcab"},
            {"ad_id": "100", "field_type": "DESCRIPTION", "old_text": "Rides across the city, any time of day",
             "new_text": "Book in seconds"}])
        self.assertIsNotNone(plan, said)
        self.assertEqual(plan["kind"], "ad-text")
        self.assertEqual([c["action"] for c in plan["changes"]], ["replace", "add", "add", "replace"])
        self.assertEqual(plan["changes"][0]["ad_group_id"], "10")
        self.assertIn("4 text edits to 2 ads", said)

    def test_text_rated_best_elsewhere_may_be_reused(self):
        plan, said = self.propose([{"ad_id": "200", "field_type": "DESCRIPTION", "old_text": "",
                                    "new_text": "Rides across the city, any time of day"}])
        self.assertIsNotNone(plan, said)

    def test_one_failing_edit_saves_nothing_and_every_problem_is_named(self):
        plan, err = self.propose([
            {"ad_id": "100", "field_type": "HEADLINE", "old_text": "Ride cheap with Bobcab",
             "new_text": "Cheap rides across the whole city now"},
            {"ad_id": "100", "field_type": "HEADLINE", "old_text": "Ride cheap with Bobcab", "new_text": "Ride cheap"},
            {"ad_id": "200", "field_type": "HEADLINE", "old_text": "", "new_text": "book  IN seconds"},
            {"ad_id": "200", "field_type": "DESCRIPTION", "old_text": "Book a ride in seconds", "new_text": ""},
            {"ad_id": "300", "field_type": "HEADLINE", "old_text": "", "new_text": "Hello"}])
        self.assertIsNone(plan)
        self.assertFalse((self.result / "result.json").exists())
        for expected in ("headlines are 1-30 characters", "must keep Bobcab", "the headline 'Book in seconds' twice",
                         "it would have 0 descriptions", "#5 (ad 300): not an ad in today's"):
            self.assertIn(expected, err)

    def test_text_the_ad_does_not_have_is_refused(self):
        _, err = self.propose([{"ad_id": "100", "field_type": "HEADLINE", "old_text": "Not there", "new_text": "New"}])
        self.assertIn("the ad has no headline 'Not there'", err)

    def test_text_pulled_before_today_is_refused(self):
        _, err = self.propose([{"ad_id": "100", "field_type": "HEADLINE", "old_text": "", "new_text": "Hi"}],
                              run="20261215T090000")
        self.assertIn("not pulled today", err)


class ApplyTests(unittest.TestCase):
    def run_apply(self, changes, rows, prior=None, **failures):
        plan = {"kind": "ad-text", "customer_id": ACCOUNT, "changes": changes,
                **({"apply_results": prior} if prior else {})}
        client = FakeGoogle.FakeClient(rows, **failures)
        report = Reports()
        receipts, complete, _ = ad_text.apply(client, plan, {"google_ads_customer_id": ACCOUNT}, report)
        return receipts, complete, client, report

    def edit(self, ad, group, action, old, new, field="HEADLINE"):
        return {"ad_id": str(ad), "ad_group_id": str(group), "field_type": field, "action": action,
                "old_text": old, "new_text": new}

    def test_each_ad_is_one_update_and_a_rejected_one_holds_back_only_itself(self):
        changes = [self.edit(100, 10, "replace", "Old 1", "New 1"), self.edit(100, 10, "add", "", "Added"),
                   self.edit(200, 20, "remove", "Old 3", "")]
        rows = [FakeGoogle.row(10, 100, ["Old 1", "Old 2"], ["D"]), FakeGoogle.row(20, 200, ["Old 3", "Keep"], ["D"])]
        receipts, complete, client, _ = self.run_apply(changes, rows, validation_error_indexes={1})
        self.assertFalse(complete)
        sent = client.google_ads_service.mutate_calls[1].mutate_operations
        self.assertEqual(len(sent), 1)
        self.assertEqual([a.text for a in sent[0].ad_operation.update.app_ad.headlines], ["New 1", "Old 2", "Added"])
        self.assertEqual([r["status"] for r in receipts], ["ok", "ok", "failed"])

    def test_a_retry_sends_only_what_is_not_live(self):
        changes = [self.edit(100, 10, "replace", "Old 1", "New 1"), self.edit(200, 20, "replace", "Old 2", "New 2")]
        prior = [{"change_index": 1, "ad_id": "100", "status": "ok"},
                 {"change_index": 2, "ad_id": "200", "status": "failed", "error": "policy"}]
        receipts, complete, client, _ = self.run_apply(changes, [FakeGoogle.row(20, 200, ["Old 2"], ["D"])], prior=prior)
        self.assertTrue(complete)
        self.assertEqual(len(client.google_ads_service.mutate_calls[1].mutate_operations), 1)

    def test_text_changed_since_approval_sends_nothing_for_that_ad(self):
        changes = [self.edit(100, 10, "replace", "Old 1", "New 1")]
        receipts, _, client, _ = self.run_apply(changes, [FakeGoogle.row(10, 100, ["Edited"], ["D"])])
        self.assertEqual([r["status"] for r in receipts], ["failed"])
        self.assertIn("the ad has no headline 'Old 1'", receipts[0]["error"])
        self.assertEqual(client.google_ads_service.mutate_calls, [])

    def test_a_lost_answer_leaves_the_change_pending(self):
        changes = [self.edit(100, 10, "replace", "Old 1", "New 1")]
        receipts, _, _, report = self.run_apply(changes, [FakeGoogle.row(10, 100, ["Old 1"], ["D"])], fail_actual=True)
        self.assertEqual([r["status"] for r in receipts], ["pending"])
        self.assertEqual([r["status"] for r in report.written[0]], ["pending"])


class KindTests(unittest.TestCase):
    def test_a_proposal_goes_live_only_with_its_own_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / "plan.json"
            plan.write_text(json.dumps({"kind": "ad-text", "customer_id": ACCOUNT, "changes": [{}]}))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(["bid-budget"], env={"BOB_PROPOSAL_FILE": str(plan), "BOB_RESOURCE_ID": ACCOUNT},
                            client=object())
        self.assertEqual(code, 2)
        self.assertIn("goes live with ad-text-apply, not bid-budget-apply", err.getvalue())


if __name__ == "__main__":
    unittest.main()

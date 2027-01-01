import datetime as dt
"""fetch pulls in pieces and skips what is pulled; bid-budget-propose fills in today's values and keeps only real changes."""

import argparse
import contextlib
import io
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from commands import bid_budget_propose, fetch
from commands.errors import CommandError
from tests.helpers import Account


def args(**given):
    defaults = {"query": None, "from_date": None, "to": None, "days": None, "all": False, "again": False}
    return argparse.Namespace(**{**defaults, **given})


class FetchTests(Account):
    def test_a_daily_query_is_pulled_in_pieces_of_seven_days(self):
        self.assertEqual([(str(a), str(b)) for a, b in fetch._pieces("campaign_daily", *fetch._range(
            args(from_date="2026-12-01", to="2026-12-15"), None))],
            [("2026-12-01", "2026-12-07"), ("2026-12-08", "2026-12-14"), ("2026-12-15", "2026-12-15")])
        self.assertEqual(len(fetch._pieces("campaign_network_period", *fetch._range(
            args(from_date="2026-12-01", to="2026-12-15"), None))), 1)

    def test_pulling_needs_your_own_sign_in(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(CommandError):
            fetch.fetch(args(query="campaign_daily", days=7))
        self.assertIn("BOB_ERROR_CODE=SIGN_IN_REQUIRED", err.getvalue())

    def test_a_window_already_pulled_is_skipped(self):
        self.pull("campaign_daily", "2026-12-09", "2026-12-15", self.campaign_days(9, 7))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(fetch.subprocess, "run") as run:
            fetch._pull("campaign_daily", *fetch._range(args(days=7), None), "config.yaml", again=False)
        run.assert_not_called()
        self.assertIn("current (pulled", out.getvalue())
        self.assertNotIn("--again", out.getvalue())

    def test_the_account_as_it_is_now_pulled_today_is_current_whatever_the_dates_or_again(self):
        self.pull("creative_text_inventory", "2026-12-09", "2026-12-15", [{"ad_id": 1, "text": "Ride"}], run="20261216T090000")   # today
        said = []
        for start, end, again in (("2026-11-30", "2026-12-06", True), ("2026-12-09", "2026-12-15", False)):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.object(fetch.subprocess, "run") as run:
                fetch._pull("creative_text_inventory", dt.date.fromisoformat(start), dt.date.fromisoformat(end),
                            "config.yaml", again=again)
            run.assert_not_called()
            said.append(out.getvalue())
        self.assertIn("current (pulled 2026-12-16 09:00; nothing made live since): --again pulls it only after", said[0])
        self.assertNotIn("--again", said[1])

    def test_a_period_pulled_before_is_pulled_again_when_asked(self):
        self.pull("campaign_daily", "2026-12-09", "2026-12-15", self.campaign_days(9, 7))
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(fetch.subprocess, "run") as run:
            run.return_value = mock.Mock(returncode=1, stdout="", stderr="boom")
            with self.assertRaises(CommandError):
                fetch._pull("campaign_daily", dt.date(2026, 12, 9), dt.date(2026, 12, 15), "config.yaml", again=True)
        run.assert_called_once()

    def test_the_config_uses_the_sign_in_and_the_manager_account(self):
        sign_in = self.data.parent / "sign-in.json"
        sign_in.write_text(json.dumps({"developer_token": "d", "client_id": "c", "client_secret": "s",
                                       "refresh_token": "r"}))
        os.environ["BOB_SIGN_IN_FILE"] = str(sign_in)
        os.environ["BOB_SETTINGS"] = json.dumps({"mcc_id": "111-222-3333"})
        self.addCleanup(os.environ.pop, "BOB_SIGN_IN_FILE")
        text = Path(fetch._config()).read_text()
        self.assertIn('login_customer_id: "1112223333"', text)
        self.assertIn('refresh_token: "r"', text)


class ProposeTests(Account):
    def setUp(self):
        super().setUp()
        self.pull("bid_budget_inputs", "2026-12-09", "2026-12-15", [
            {"campaign_id": str(cid), "campaign_name": f"Campaign {cid}", "campaign_status": "ENABLED",
             "campaign_budget_id": str(cid * 10), "daily_budget": 1000, "target_cpa": 100, "cost": 7000}
            for cid in (1, 2)], run="20261216T080000")

    def test_only_real_changes_are_proposed_with_their_current_values(self):
        result = self.data.parent / "result"
        result.mkdir()
        os.environ["BOB_RESULT_DIR"] = str(result)
        self.addCleanup(os.environ.pop, "BOB_RESULT_DIR")
        changes = json.dumps([{"campaign_id": "1", "target_cpa": 105, "rationale": "CPA under target"},
                              {"campaign_name": "Campaign 2", "daily_budget": 1000}])
        with contextlib.redirect_stdout(io.StringIO()):
            bid_budget_propose.bid_budget_propose(argparse.Namespace(changes=changes, rationale=""))
        saved = json.loads((result / "result.json").read_text())
        self.assertEqual(saved["kind"], "proposal")
        self.assertEqual(saved["proposal"]["changes"], [
            {"campaign_id": "1", "campaign_name": "Campaign 1", "rationale": "CPA under target",
             "current_target_cpa": 100.0, "proposed_target_cpa": 105.0}])

    def test_bids_pulled_before_today_are_refused(self):
        os.environ["BOB_TODAY"] = "2026-12-17"
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(CommandError):
            bid_budget_propose.bid_budget_propose(argparse.Namespace(changes='[{"campaign_id": "1", "target_cpa": 105}]', rationale=""))
        self.assertIn("not pulled today", err.getvalue())


if __name__ == "__main__":
    unittest.main()

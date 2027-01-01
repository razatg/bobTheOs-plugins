"""Every example script in the skill runs on a made-up account and passes the checks."""

import contextlib
import datetime as dt
import io
import os
import random
import unittest
from pathlib import Path

from gads.run import main
from tests.helpers import Account

EXAMPLES = Path(__file__).resolve().parents[1] / "skills" / "google-ads-dist" / "examples"
CAMPAIGNS = {"1": "Brand", "2": "Generic", "3": "Retarget"}


def days(start, end):
    day = dt.date.fromisoformat(start)
    while day <= dt.date.fromisoformat(end):
        yield day.isoformat()
        day += dt.timedelta(days=1)


class ExampleTests(Account):
    def setUp(self):
        super().setUp()
        rng = random.Random(7)
        metrics = lambda: {"impressions": rng.randint(800, 1200), "clicks": rng.randint(30, 60),
                           "cost": round(rng.uniform(80, 120), 2), "installs": rng.randint(2, 6),
                           "in_app_conversions": rng.randint(0, 3), "conversions": rng.randint(2, 6)}
        self.pull("campaign_daily", "2026-11-01", "2026-12-15", [
            {"campaign_id": cid, "campaign_name": name, "date": day, **metrics()}
            for day in days("2026-11-01", "2026-12-15") for cid, name in CAMPAIGNS.items()])
        self.pull("network_daily", "2026-11-30", "2026-12-13", [
            {"campaign_id": cid, "campaign_name": name, "date": day, "network": network, **metrics()}
            for day in days("2026-11-30", "2026-12-13") for cid, name in CAMPAIGNS.items()
            for network in ("SEARCH", "YOUTUBE")])
        self.pull("change_history", "2026-12-07", "2026-12-13", [
            {"changed_at": "2026-12-09 10:00:00", "user_email": "someone@example.com", "client_type": "GOOGLE_ADS_WEB_CLIENT",
             "change_resource_type": "CAMPAIGN_BUDGET", "operation": "UPDATE", "change_resource_name": "x",
             "campaign_id": "1", "ad_group_id": "", "asset_id": "", "changed_fields": "amount_micros"}],
            run="20261216T070000")
        self.pull("bid_budget_inputs", "2026-12-09", "2026-12-15", [
            {"campaign_id": cid, "campaign_name": name, "campaign_status": "ENABLED", "campaign_budget_id": cid,
             "daily_budget": 110, "target_cpa": 30, **metrics()} for cid, name in CAMPAIGNS.items()],
            run="20261216T070000")
        self.pull("creative_asset_daily", "2026-12-01", "2026-12-15", [
            {"campaign_id": cid, "campaign_name": name, "ad_group_id": f"{cid}0", "ad_group_name": "Group",
             "asset_id": f"{cid}{asset}",
             "asset_name": f"Asset {asset}", "asset_type": "TEXT", "field_type": "HEADLINE", "date": day,
             "performance_label": "LOW" if asset == 1 else "GOOD", **{**metrics(), "impressions": 9000}}
            for day in days("2026-12-01", "2026-12-15") for cid, name in CAMPAIGNS.items() for asset in (1, 2)])
        self.pull("creative_text_inventory", "2026-12-09", "2026-12-15", [
            {"campaign_id": cid, "campaign_name": name, "ad_group_id": f"{cid}0", "ad_group_name": "Group",
             "ad_id": f"{cid}00{ad}", "ad_status": "ENABLED", "asset_id": f"{cid}{asset}", "asset_text": f"Headline {asset}",
             "field_type": "HEADLINE", "performance_label": "LOW" if asset == 1 else "GOOD"}
            for cid, name in CAMPAIGNS.items() for ad in (1, 2) for asset in (1, 2)], run="20261216T070000")
        here = os.getcwd()
        os.chdir(self.data)
        self.addCleanup(os.chdir, here)

    def test_every_example_passes_its_checks(self):
        os.environ["BOB_SETTINGS"] = '{"primary_goal": "installs", "creative_min_impressions": 1000, "cac_ceiling": 20}'
        for example in sorted(EXAMPLES.glob("*.py")):
            with self.subTest(example.name):
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = main(str(example))
                self.assertEqual(code, 0, err.getvalue())
                self.assertIn("Checked:", out.getvalue())


if __name__ == "__main__":
    unittest.main()

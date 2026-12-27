"""campaign-propose and campaign-apply: new campaigns and ad groups with their ads, and changes to campaigns and ad
groups, from a plan the agent writes; one campaign at a time, all of it or none."""

import argparse
import contextlib
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from apply import campaigns
from apply.main import Report
from commands import campaign_propose as propose
from commands.errors import CommandError
from tests import fake_ads_client as fake
from tests.helpers import ACCOUNT, Account

SETUP = [{"customer_id": ACCOUNT, "campaign_id": "1", "campaign_name": "Bike - Pune - Installs", "campaign_status":
          "ENABLED", "subtype": "APP_CAMPAIGN", "app_id": "com.example.app", "app_store": "GOOGLE_APP_STORE",
          "goal": "OPTIMIZE_INSTALLS_TARGET_INSTALL_COST", "target_cpa": 40, "target_roas": "", "daily_budget": 5000,
          "start_date_time": "2026-01-01 00:00:00", "end_date_time": "", "conversion_actions": ""},
         {"customer_id": ACCOUNT, "campaign_id": "2", "campaign_name": "Excluded", "campaign_status": "ENABLED",
          "subtype": "APP_CAMPAIGN", "app_id": "com.example.app", "app_store": "GOOGLE_APP_STORE",
          "goal": "OPTIMIZE_INSTALLS_TARGET_INSTALL_COST", "target_cpa": 40, "target_roas": "", "daily_budget": 100,
          "start_date_time": "", "end_date_time": "", "conversion_actions": ""}]
GROUPS = [{"customer_id": ACCOUNT, "campaign_id": "1", "campaign_name": "Bike - Pune - Installs",
           "campaign_status": "ENABLED", "ad_group_id": "10", "ad_group_name": "Commute", "ad_group_status": "ENABLED"}]
AD = {"source": "written", "headlines": ["Christmas rides", "Book a bike"], "descriptions": ["Festive rides"],
      "images": [{"image": "xmas.png", "source": "made"}], "videos": [{"video": "https://youtu.be/dQw4w9WgXcQ",
                                                                      "source": "given"}]}


class Reports(Report):
    def __init__(self):
        super().__init__(None)

    def write(self, receipts, complete=False, summary=""):
        pass


class ProposeTests(Account):
    def setUp(self):
        super().setUp()
        os.environ["BOB_GOALS"] = json.dumps({"excluded_entities": ["2"]})
        self.result = Path(self.tmp.name) / "result"
        self.result.mkdir()
        sign_in = Path(self.tmp.name) / "sign-in.json"
        sign_in.write_text("{}")
        for key, value in (("BOB_RESULT_DIR", str(self.result)), ("BOB_SIGN_IN_FILE", str(sign_in))):
            os.environ[key] = value
            self.addCleanup(os.environ.pop, key, None)
        self.pull("campaign_setup", "2026-12-16", "2026-12-16", SETUP, run="20261216T070000")
        self.pull("ad_group_inventory", "2026-12-16", "2026-12-16", GROUPS, run="20261216T070000")
        self.image = Path(self.tmp.name) / "xmas.png"
        self.image.write_bytes(fake.png(1200, 628))
        self.service = fake.Service({"language_constant": [
            NS(language_constant=NS(id=1000, code="en", name="English"))]})
        places = {"Pune": [(1007768, "Pune,Maharashtra,India")], "Springfield": [(1, "Springfield,IL"), (2, "Springfield,MO")]}
        patcher = mock.patch("commands.dry_run.google_client", return_value=fake.client(self.service, places))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_propose(self, plan):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                propose.campaign_propose(argparse.Namespace(plan=json.dumps(plan), images=[str(self.image)],
                                                            rationale=""))
            except CommandError:
                return None, err.getvalue()
        return json.loads((self.result / "result.json").read_text()), out.getvalue()

    def test_new_ad_groups_go_in_a_campaign_named_in_the_plan_and_start_paused(self):
        saved, page = self.run_propose({"ad_groups": [{"campaign": "Bike - Pune - Installs", "name": "Christmas",
                                                        "ad": AD}]})
        item, = saved["proposal"]["changes"]
        self.assertEqual((item["type"], item["campaign_id"], item["status"]), ("new_ad_group", "1", "PAUSED"))
        self.assertEqual([entry["ref"] for entry in item["ad"]["images"] + item["ad"]["videos"]],
                         ["images/xmas.png", "youtube:dQw4w9WgXcQ"])
        self.assertEqual(saved["proposal"]["files"], ["images/xmas.png"])
        self.assertIn("starts paused", page)
        self.assertIn("| headline | Christmas rides | written |", page)
        self.assertIn("landscape | made |", page)
        check, = self.service.requests
        self.assertTrue(check.validate_only)
        self.assertEqual(fake.kinds(check), ["asset_operation", "asset_operation", "ad_group_operation",
                                             "ad_group_ad_operation"])

    def test_a_new_campaign_gets_places_and_languages_looked_up_and_shows_its_spend(self):
        saved, page = self.run_propose({"campaigns": [{
            "name": "Bike - Nashik - Installs", "type": "installs", "app_id": "com.example.app", "app_store": "google",
            "goal": "OPTIMIZE_INSTALLS_TARGET_INSTALL_COST", "target_cpa": 35, "daily_budget": 2500,
            "locations": ["Pune"], "languages": ["en"], "conversion_actions": ["customers/1/conversionActions/77"],
            "start": "2026-12-24", "ad_groups": [{"name": "Christmas", "ad": AD}]}]})
        item, = saved["proposal"]["changes"]
        self.assertEqual((item["locations"], item["languages"], item["conversion_actions"]),
                         (["1007768"], ["1000"], ["77"]))
        self.assertIn("New daily budget: 2,500.00 INR in all", page)
        operations = fake.kinds(self.service.requests[-1])
        self.assertEqual(operations[2:6], ["campaign_budget_operation", "campaign_operation",
                                           "campaign_criterion_operation", "campaign_criterion_operation"])
        campaign = self.service.requests[-1].mutate_operations[3].campaign_operation.create
        self.assertEqual((campaign.target_cpa.target_cpa_micros, campaign.start_date_time),
                         (35_000_000, "2026-12-24 00:00:00"))

    def test_every_problem_is_listed_and_nothing_saved(self):
        saved, err = self.run_propose({
            "ad_groups": [{"campaign": "1", "name": "Commute", "ad": AD},
                          {"campaign": "Nope", "name": "X", "ad": AD},
                          {"campaign": "Excluded", "name": "Y", "ad": AD}],
            "campaigns": [{"name": "Z", "app_id": "a", "app_store": "google", "goal": "OPTIMIZE_INSTALLS_TARGET_INSTALL_COST",
                           "daily_budget": 10, "locations": ["Springfield"]}],
            "changes": [{"ad_group": "10", "status": "paused", "locations": {"add": ["Pune"]}}]})
        self.assertIsNone(saved)
        for expected in ("already has an ad group called 'Commute'", "no campaign 'Nope'", "is excluded",
                         "needs target_cpa above 0", "'Springfield' is more than one place",
                         "an ad group has no locations"):
            self.assertIn(expected, err)
        self.assertEqual([r for r in self.service.requests if r.validate_only], [])

    def test_a_change_records_what_it_changes_from(self):
        saved, page = self.run_propose({"changes": [{"ad_group": "Commute", "campaign": "1", "status": "paused"},
                                                    {"campaign": "1", "end": "2026-12-26"}]})
        group, campaign = saved["proposal"]["changes"]
        self.assertEqual((group["level"], group["id"], group["before"], group["set"]),
                         ("ad_group", "10", {"status": "ENABLED"}, {"status": "PAUSED"}))
        self.assertEqual((campaign["level"], campaign["before"]), ("campaign", {"end": ""}))
        self.assertIn("status ENABLED → PAUSED", page)


def live(campaign_rows=(), group_rows=()):
    return {"campaign": [NS(campaign=NS(id=i, name=n, status=NS(name=s), end_date_time=e))
                         for i, n, s, e in campaign_rows],
            "ad_group": [NS(campaign=NS(id=c), ad_group=NS(id=i, name=n, status=NS(name=s)))
                         for c, i, n, s in group_rows]}


class ApplyTests(Account):
    def setUp(self):
        super().setUp()
        self.files = Path(self.tmp.name) / "files"
        self.files.mkdir()
        (self.files / "xmas.png").write_bytes(fake.png(1200, 628))
        self.profile = {"google_ads_customer_id": ACCOUNT, "goals": {"excluded_entities": []}}
        self.ad = {"headlines": [{"text": "Christmas rides", "source": "written"}],
                   "descriptions": [{"text": "Festive", "source": "written"}],
                   "images": [{"ref": "images/xmas.png", "source": "made"}],
                   "videos": [{"ref": "youtube:dQw4w9WgXcQ", "source": "given"}]}

    def plan(self, items):
        return {"kind": "campaign", "customer_id": ACCOUNT, "changes": items,
                "files": {"images/xmas.png": str(self.files / "xmas.png")}}

    def new_group(self, campaign="1", name="Christmas"):
        return {"type": "new_ad_group", "campaign_id": campaign, "campaign_name": f"C{campaign}", "name": name,
                "status": "PAUSED", "ad": self.ad}

    def test_each_campaign_is_one_request_and_media_are_made_once(self):
        service = fake.Service(live([(1, "C1", "ENABLED", ""), (3, "C3", "ENABLED", "")]))
        items = [self.new_group("1"), self.new_group("3"), self.new_group("1", "New Year")]
        receipts, complete, _ = campaigns.apply(fake.client(service), self.plan(items), self.profile, Reports())
        self.assertTrue(complete)
        assets, first, second = service.sent()
        self.assertEqual(fake.kinds(assets), ["asset_operation", "asset_operation"])
        self.assertEqual(fake.kinds(first), ["ad_group_operation", "ad_group_ad_operation"] * 2)
        self.assertFalse(first.partial_failure)
        self.assertEqual(len(second.mutate_operations), 2)
        ad = first.mutate_operations[1].ad_group_ad_operation.create.ad.app_ad
        self.assertEqual(ad.images[0].asset, "customers/1234567890/asset_operation/9001")
        self.assertEqual([r["status"] for r in receipts], ["ok", "ok", "ok"])
        self.assertTrue(all(r["id"] for r in receipts))

    def test_a_new_campaign_with_its_ad_groups_goes_in_whole(self):
        service = fake.Service(live())
        item = {"type": "new_campaign", "name": "Nashik", "campaign_name": "Nashik", "subtype": "APP_CAMPAIGN",
                "app_id": "com.example.app", "app_store": "GOOGLE_APP_STORE",
                "goal": "OPTIMIZE_INSTALLS_WITHOUT_TARGET_INSTALL_COST", "target_cpa": None, "target_roas": None,
                "daily_budget": 1000, "status": "PAUSED", "locations": ["1007768"], "languages": ["1000"],
                "conversion_actions": [], "start": "", "end": "2027-01-02",
                "ad_groups": [{"name": "Christmas", "status": "ENABLED", "ad": self.ad}]}
        receipts, complete, _ = campaigns.apply(fake.client(service), self.plan([item]), self.profile, Reports())
        self.assertTrue(complete)
        request = service.sent()[-1]
        self.assertEqual(fake.kinds(request), ["campaign_budget_operation", "campaign_operation",
                                               "campaign_criterion_operation", "campaign_criterion_operation",
                                               "ad_group_operation", "ad_group_ad_operation"])
        campaign = request.mutate_operations[1].campaign_operation.create
        self.assertEqual(campaign._pb.WhichOneof("campaign_bidding_strategy"), "maximize_conversions")
        self.assertEqual(campaign.end_date_time, "2027-01-02 23:59:59")
        self.assertEqual(receipts[0]["id"], "9004")

    def test_a_retry_takes_what_is_already_there_as_made(self):
        service = fake.Service(live([(1, "C1", "ENABLED", "")], [(1, 55, "Christmas", "PAUSED")]))
        receipts, complete, _ = campaigns.apply(fake.client(service), self.plan([self.new_group()]), self.profile,
                                                Reports())
        self.assertTrue(complete)
        self.assertEqual((receipts[0]["status"], receipts[0]["id"]), ("ok", "55"))
        self.assertEqual(service.sent(), [])

    def test_a_change_goes_only_if_nothing_moved_since_it_was_proposed(self):
        pause = {"type": "change", "level": "ad_group", "id": "10", "campaign_id": "1", "name_now": "Commute",
                 "set": {"status": "PAUSED"}, "before": {"status": "ENABLED"}}
        for state, status, sent in (("ENABLED", "ok", 1), ("PAUSED", "ok", 0), ("REMOVED_BY_HAND", "failed", 0)):
            service = fake.Service(live([(1, "C1", "ENABLED", "")], [(1, 10, "Commute", state)]))
            receipts, _, _ = campaigns.apply(fake.client(service), self.plan([pause]), self.profile, Reports())
            self.assertEqual((receipts[0]["status"], len(service.sent())), (status, sent), state)
        update = fake.Service(live([(1, "C1", "ENABLED", "")], [(1, 10, "Commute", "ENABLED")]))
        campaigns.apply(fake.client(update), self.plan([pause]), self.profile, Reports())
        operation = update.sent()[0].mutate_operations[0].ad_group_operation
        self.assertEqual((list(operation.update_mask.paths), operation.update.status.name), (["status"], "PAUSED"))

    def test_a_campaign_google_says_to_try_again_is_sent_again(self):
        service = fake.Service(live([(1, "C1", "ENABLED", "")]))
        service.refuse = lambda request: ([0], "database_error: CONCURRENT_MODIFICATION") \
            if len(service.sent()) == 2 else None
        with mock.patch("apply.mutations.time.sleep") as wait:
            receipts, complete, _ = campaigns.apply(fake.client(service), self.plan([self.new_group("1")]),
                                                    self.profile, Reports())
        self.assertTrue(complete)
        self.assertEqual(len(service.sent()), 3)      # the media, the refused campaign, the campaign again
        wait.assert_called_once_with(2)

    def test_a_refused_campaign_holds_back_only_itself(self):
        service = fake.Service(live([(1, "C1", "ENABLED", ""), (3, "C3", "ENABLED", "")]))
        service.refuse = lambda request: [1] if not request.validate_only and len(service.sent()) == 2 else None
        receipts, complete, _ = campaigns.apply(fake.client(service), self.plan([self.new_group("1"),
                                                                                 self.new_group("3")]),
                                                self.profile, Reports())
        self.assertFalse(complete)
        self.assertEqual([r["status"] for r in receipts], ["failed", "ok"])
        self.assertIn("refused 1", receipts[0]["error"])

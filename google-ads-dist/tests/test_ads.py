"""ads-propose and ads-apply: any edit to an app ad's text, images and videos, from wherever they were given, checked
with Google's rules, the account's and Google's own check; made live ad by ad."""

import argparse
import contextlib
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from apply import ads
from apply.main import ApplyError, Report, main
from apply.mutations import shape, youtube_id
from commands import ads_propose as propose
from commands.errors import CommandError
from tests import fake_ads_client as fake
from tests.helpers import ACCOUNT, Account

VIDEO = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def live_ad(ad_id, headlines, descriptions, images=(), videos=(), campaign=1, group=10, status="ENABLED"):
    app_ad = NS(headlines=[NS(text=t) for t in headlines], descriptions=[NS(text=t) for t in descriptions],
                images=[NS(asset=f"customers/{ACCOUNT}/assets/{a}") for a in images],
                youtube_videos=[NS(asset=f"customers/{ACCOUNT}/assets/{a}") for a in videos])
    return NS(campaign=NS(id=campaign), ad_group=NS(id=group),
              ad_group_ad=NS(status=NS(name=status), ad=NS(id=ad_id, app_ad=app_ad)))


def text_rows(ad_id, texts, campaign="1", group="10"):
    return [{"customer_id": ACCOUNT, "campaign_id": campaign, "campaign_name": f"Campaign {campaign}",
             "ad_group_id": group, "ad_group_name": f"Group {group}", "ad_id": ad_id, "ad_status": "ENABLED",
             "asset_id": str(900 + n), "asset_text": text, "field_type": field, "performance_label": "GOOD"}
            for n, (field, text) in enumerate(texts)]


def asset_rows(ad_id, assets, campaign="1", group="10"):
    return [{"customer_id": ACCOUNT, "campaign_id": campaign, "campaign_name": f"Campaign {campaign}",
             "ad_group_id": group, "ad_group_name": f"Group {group}", "ad_id": ad_id, "ad_status": "ENABLED",
             "asset_id": asset} for asset in assets]


class Reports(Report):
    def __init__(self):
        super().__init__(None)
        self.written = []

    def write(self, receipts, complete=False, summary=""):
        self.written.append([dict(item) for item in receipts])


class ProposeTests(Account):
    def setUp(self):
        super().setUp()
        self.result = Path(self.tmp.name) / "result"
        self.result.mkdir()
        sign_in = Path(self.tmp.name) / "sign-in.json"
        sign_in.write_text("{}")
        for key, value in (("BOB_RESULT_DIR", str(self.result)), ("BOB_SIGN_IN_FILE", str(sign_in))):
            os.environ[key] = value
            self.addCleanup(os.environ.pop, key, None)
        run = "20261216T070000"
        self.pull("creative_text_inventory", "2026-12-16", "2026-12-16", text_rows("100", [
            ("HEADLINE", "Ride for less"), ("HEADLINE", "Book a bike"), ("DESCRIPTION", "Rides in minutes")]), run=run)
        self.pull("creative_image_inventory", "2026-12-16", "2026-12-16", asset_rows("100", ["701"]), run=run)
        self.pull("creative_video_inventory", "2026-12-16", "2026-12-16", asset_rows("100", ["801"]), run=run)
        self.image = Path(self.tmp.name) / "xmas-square.png"
        self.image.write_bytes(fake.png(1200, 1200))
        self.service = fake.Service()
        patcher = mock.patch("commands.dry_run.google_client", return_value=fake.client(self.service))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_propose(self, rows, images=None):
        changes = Path(self.tmp.name) / "changes.json"
        changes.write_text(json.dumps(rows))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                propose.ads_propose(argparse.Namespace(changes=str(changes), images=images, rationale="Christmas"))
            except CommandError:
                return None, err.getvalue()
        return json.loads((self.result / "result.json").read_text()), out.getvalue()

    def test_text_image_and_video_edits_are_one_proposal_google_has_checked(self):
        saved, out = self.run_propose([
            {"ad_id": "100", "field": "HEADLINE", "old": "Ride for less", "new": "Christmas rides for less",
             "source": "written"},
            {"ad_id": "100", "field": "IMAGE", "old": "", "new": "xmas-square.png", "source": "given"},
            {"ad_id": "100", "field": "VIDEO", "old": "801", "new": VIDEO, "source": "given"}],
            images=[str(self.image)])
        plan = saved["proposal"]
        self.assertEqual(plan["kind"], "ads")
        self.assertEqual([c["new"] for c in plan["changes"]],
                         ["Christmas rides for less", "images/xmas-square.png", "youtube:dQw4w9WgXcQ"])
        self.assertEqual(plan["files"], ["images/xmas-square.png"])
        self.assertIn("images/xmas-square.png", plan["image_sha256"])
        self.assertIn("2 given, 1 written", out)
        check, = self.service.requests
        self.assertTrue(check.validate_only)
        self.assertEqual(fake.kinds(check), ["asset_operation", "asset_operation", "ad_operation"])
        update = check.mutate_operations[2].ad_operation.update
        self.assertEqual([h.text for h in update.app_ad.headlines], ["Christmas rides for less", "Book a bike"])
        self.assertEqual(len(update.app_ad.images), 2)

    def test_a_text_edit_needs_only_the_text_pull_and_sends_only_that_text(self):
        for query in ("creative_image_inventory", "creative_video_inventory"):
            for path in (self.data / "raw" / query).glob("*.csv"):
                path.unlink()
        saved, _ = self.run_propose([{"ad_id": "100", "field": "DESCRIPTION", "old": "Rides in minutes",
                                      "new": "Festive rides in minutes", "source": "written"}])
        self.assertEqual(len(saved["proposal"]["changes"]), 1)
        update = self.service.requests[0].mutate_operations[0].ad_operation
        self.assertEqual(list(update.update_mask.paths), ["app_ad.descriptions"])
        self.assertEqual(len(update.update.app_ad.images), 0)

    def test_every_missing_pull_is_named_at_once(self):
        for query in ("creative_text_inventory", "creative_image_inventory"):
            for path in (self.data / "raw" / query).glob("*.csv"):
                path.unlink()
        saved, err = self.run_propose([
            {"ad_id": "100", "field": "HEADLINE", "old": "", "new": "Merry rides", "source": "written"},
            {"ad_id": "100", "field": "IMAGE", "old": "", "new": "asset:702", "source": "given"}])
        self.assertIsNone(saved)
        self.assertIn("fetch --query creative_image_inventory, fetch --query creative_text_inventory", err)

    def test_new_text_without_where_it_came_from_saves_nothing(self):
        saved, err = self.run_propose([{"ad_id": "100", "field": "HEADLINE", "old": "", "new": "Merry rides"}])
        self.assertIsNone(saved)
        self.assertIn("source must be given, written, made", err)
        self.assertEqual(self.service.requests, [])

    def test_every_problem_is_listed_and_nothing_saved(self):
        saved, err = self.run_propose([
            {"ad_id": "100", "field": "HEADLINE", "old": "Book a bike", "new": "A headline far longer than thirty",
             "source": "written"},
            {"ad_id": "555", "field": "DESCRIPTION", "old": "", "new": "Hi", "source": "given"},
            {"ad_id": "100", "field": "IMAGE", "old": "", "new": "missing.png", "source": "given"}])
        self.assertIsNone(saved)
        for expected in ("1-30 characters", "not an ad in today's", "no image 'missing.png'"):
            self.assertIn(expected, err)

    def test_what_google_refuses_is_named_and_nothing_saved(self):
        self.service.refuse = lambda request: [0]
        saved, err = self.run_propose([
            {"ad_id": "100", "field": "DESCRIPTION", "old": "", "new": "Festive offers", "source": "written"}])
        self.assertIsNone(saved)
        self.assertIn("ad 100: refused 0", err)

    def test_a_creative_replaces_what_its_images_were_made_from(self):
        folder = Path(self.tmp.name) / "creative"
        (folder / "out").mkdir(parents=True)
        (folder / "out" / "new.png").write_bytes(fake.png(1200, 628))
        creative = folder / "creative.json"
        creative.write_text(json.dumps({"type": "creative", "version": 1, "outputs": [
            {"file": "out/new.png", "media": "image", "derived_from": ["701"], "status": "ready"}]}))
        changes = argparse.Namespace(changes=None, images=[str(creative)], rationale="")
        with contextlib.redirect_stdout(io.StringIO()):
            propose.ads_propose(changes)
        plan = json.loads((self.result / "result.json").read_text())["proposal"]
        self.assertEqual([(c["old"], c["new"], c["source"]) for c in plan["changes"]],
                         [("701", "images/new.png", "made")])


class ApplyTests(Account):
    def setUp(self):
        super().setUp()
        self.files = Path(self.tmp.name) / "files"
        self.files.mkdir()
        (self.files / "x.png").write_bytes(fake.png(1200, 1200))
        self.profile = {"google_ads_customer_id": ACCOUNT, "goals": {}}

    def plan(self, changes):
        return {"kind": "ads", "customer_id": ACCOUNT, "changes": changes,
                "files": {"images/x.png": str(self.files / "x.png")}}

    def test_new_media_are_made_once_then_each_ad_updated(self):
        service = fake.Service({"ad_group_ad": [live_ad(100, ["A", "B"], ["D"], ["701"]),
                                                live_ad(200, ["A", "C"], ["D"], ["701"], group=20)]})
        changes = [{"ad_id": ad, "field": "IMAGE", "action": "add", "old": "", "new": "images/x.png", "source": "made"}
                   for ad in ("100", "200")]
        changes.append({"ad_id": "100", "field": "VIDEO", "action": "add", "old": "", "new": "youtube:dQw4w9WgXcQ",
                        "source": "given"})
        receipts, complete, _ = ads.apply(fake.client(service), self.plan(changes), self.profile, Reports())
        self.assertTrue(complete)
        assets, updates = service.sent()
        self.assertEqual(fake.kinds(assets), ["asset_operation", "asset_operation"])
        self.assertEqual(fake.kinds(updates), ["ad_operation", "ad_operation"])
        self.assertTrue(updates.partial_failure)
        first = updates.mutate_operations[0].ad_operation.update.app_ad
        self.assertEqual([i.asset for i in first.images],
                         [f"customers/{ACCOUNT}/assets/701", "customers/1234567890/asset_operation/9001"])
        self.assertEqual([v.asset for v in first.youtube_videos], ["customers/1234567890/asset_operation/9002"])
        self.assertEqual([r["status"] for r in receipts], ["ok", "ok", "ok"])

    def test_an_ad_that_changed_holds_back_only_itself(self):
        service = fake.Service({"ad_group_ad": [live_ad(100, ["A", "B"], ["D"]), live_ad(200, ["Z", "C"], ["D"])]})
        changes = [{"ad_id": ad, "field": "HEADLINE", "action": "replace", "old": "A", "new": "New A",
                    "source": "written"} for ad in ("100", "200")]
        receipts, complete, _ = ads.apply(fake.client(service), self.plan(changes), self.profile, Reports())
        self.assertFalse(complete)
        self.assertEqual([r["status"] for r in receipts], ["ok", "failed"])
        self.assertIn("has no headline 'A'", receipts[1]["error"])

    def test_no_answer_leaves_changes_pending_and_a_refusal_fails_them(self):
        for setup, status in ((lambda s: setattr(s, "no_answer", True), "pending"),
                              (lambda s: setattr(s, "refuse", lambda request: [0]), "failed")):
            service = fake.Service({"ad_group_ad": [live_ad(100, ["A", "B"], ["D"])]})
            setup(service)
            change = {"ad_id": "100", "field": "DESCRIPTION", "action": "add", "old": "", "new": "E",
                      "source": "written"}
            receipts, _, _ = ads.apply(fake.client(service), self.plan([change]), self.profile, Reports())
            self.assertEqual(receipts[0]["status"], status)

    def test_google_saying_try_again_is_retried_and_many_ads_go_in_batches(self):
        service = fake.Service({"ad_group_ad": [live_ad(n, ["A", "B"], ["D"], ["701"]) for n in range(1000, 1250)]})
        service.refuse = lambda request: ([0, 1], "database_error: CONCURRENT_MODIFICATION") \
            if len(service.requests) == 1 else None
        changes = [{"ad_id": str(n), "field": "DESCRIPTION", "action": "add", "old": "", "new": "E",
                    "source": "written"} for n in range(1000, 1250)]
        with mock.patch("apply.mutations.time.sleep") as wait:
            receipts, complete, _ = ads.apply(fake.client(service), self.plan(changes), self.profile, Reports())
        self.assertTrue(complete)
        self.assertEqual([len(r.mutate_operations) for r in service.sent()], [100, 100, 100, 50])
        wait.assert_called_once_with(2)
        self.assertEqual({r["status"] for r in receipts}, {"ok"})
        self.assertEqual(list(service.sent()[0].mutate_operations[0].ad_operation.update_mask.paths),
                         ["app_ad.descriptions"])

    def test_what_google_keeps_refusing_fails_after_the_retries_and_other_refusals_are_not_retried(self):
        for code, tries in (("database_error: CONCURRENT_MODIFICATION", 4), ("test: REFUSED", 1)):
            service = fake.Service({"ad_group_ad": [live_ad(100, ["A", "B"], ["D"])]})
            service.refuse = lambda request, code=code: ([0], code)
            change = {"ad_id": "100", "field": "DESCRIPTION", "action": "add", "old": "", "new": "E",
                      "source": "written"}
            with mock.patch("apply.mutations.time.sleep"):
                receipts, _, _ = ads.apply(fake.client(service), self.plan([change]), self.profile, Reports())
            self.assertEqual(len(service.sent()), tries)
            self.assertEqual(receipts[0]["status"], "failed")
            self.assertIn(code, receipts[0]["error"])

    def test_an_image_changed_after_approval_sends_nothing(self):
        service = fake.Service({"ad_group_ad": [live_ad(100, ["A", "B"], ["D"])]})
        plan = self.plan([{"ad_id": "100", "field": "IMAGE", "action": "add", "old": "", "new": "images/x.png",
                           "source": "given"}])
        plan["image_sha256"] = {"images/x.png": "0" * 64}
        with self.assertRaisesRegex(ApplyError, "changed after it was approved"):
            ads.apply(fake.client(service), plan, self.profile, Reports())
        self.assertEqual(service.requests, [])

    def test_a_proposal_goes_live_only_with_its_own_kind_and_marks_pulls_stale(self):
        plan_file = Path(self.tmp.name) / "plan.json"
        plan_file.write_text(json.dumps(self.plan([{"ad_id": "100", "field": "DESCRIPTION", "action": "add",
                                                    "old": "", "new": "E", "source": "written"}])))
        env = {"BOB_PROPOSAL_FILE": str(plan_file), "BOB_RESOURCE_ID": ACCOUNT, "BOB_DATA_DIR": str(self.data)}
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(["campaign"], env, client=object()), 2)
        self.assertIn("goes live with ads-apply", err.getvalue())
        service = fake.Service({"ad_group_ad": [live_ad(100, ["A", "B"], ["D"])]})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["ads"], env, client=fake.client(service)), 0)
        self.assertTrue((self.data / "raw" / "changed_at").is_file())


class PartsTests(Account):
    def test_youtube_links_and_image_shapes(self):
        for link in (VIDEO, "https://youtu.be/dQw4w9WgXcQ", "https://www.youtube.com/shorts/dQw4w9WgXcQ",
                     "dQw4w9WgXcQ"):
            self.assertEqual(youtube_id(link), "dQw4w9WgXcQ")
        self.assertEqual(youtube_id("https://vimeo.com/1"), "")
        self.assertEqual([shape(1200, 628), shape(1200, 1200), shape(1200, 1500), shape(1080, 1920)],
                         ["landscape", "square", "portrait", "0.56:1"])

    def test_a_pull_from_before_a_change_went_live_is_stale(self):
        from gads.data import LoadError, latest

        self.pull("ad_group_inventory", "2026-12-16", "2026-12-16", [{"ad_group_id": "1"}], run="20261216T070000")
        (self.data / "raw" / "changed_at").write_text("2026-12-16T08:00:00\n")
        with self.assertRaisesRegex(LoadError, "pulled before a change went live"):
            latest("ad_group_inventory")
        self.pull("ad_group_inventory", "2026-12-16", "2026-12-16", [{"ad_group_id": "1"}], run="20261216T090000")
        self.assertEqual(len(latest("ad_group_inventory")), 1)

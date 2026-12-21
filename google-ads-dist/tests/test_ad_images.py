"""Ad images: image-set hands chosen images to an image-making plugin; ad-images-propose takes its creative and puts
each new image where it was made from (or where --changes says); the apply step uploads each image once and updates
ad by ad."""

import argparse
import contextlib
import io
import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

from apply import ad_images
from apply.main import ApplyError, Report
from commands.errors import CommandError
from commands.image_propose import ad_images_propose
from commands.image_set import image_set
from tests.helpers import ACCOUNT, Account


def png(width, height):
    return b"\x89PNG\r\n\x1a\n" + b"\0" * 8 + width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\0" * 8


def image(ad, asset_id, campaign="1", group="10"):
    return {"customer_id": ACCOUNT, "campaign_id": campaign, "campaign_name": f"Campaign {campaign}",
            "ad_group_id": group, "ad_group_name": f"Group {group}", "ad_id": ad, "ad_status": "ENABLED",
            "asset_id": asset_id, "image_url": f"https://tpc.googlesyndication.com/{asset_id}.png",
            "image_width": 1200, "image_height": 628, "mime_type": "IMAGE_PNG"}


LIVE = [image("100", "701"), image("100", "702"), image("200", "701", group="20")]


class Reports(Report):
    def __init__(self):
        super().__init__(None)
        self.written = []

    def write(self, receipts, complete=False, summary=""):
        self.written.append([dict(item) for item in receipts])


class ProposeTests(Account):
    def setUp(self):
        super().setUp()
        self.pull("creative_image_inventory", "2026-12-09", "2026-12-15", LIVE, run="20261216T070000")
        self.result = Path(self.tmp.name) / "result"
        self.result.mkdir()
        os.environ["BOB_RESULT_DIR"] = str(self.result)
        self.addCleanup(os.environ.pop, "BOB_RESULT_DIR", None)
        made = Path(self.tmp.name) / "creative"
        (made / "outputs").mkdir(parents=True)
        (made / "outputs" / "new-701.png").write_bytes(png(1200, 628))
        (made / "outputs" / "draft.png").write_bytes(png(1200, 628))
        self.creative = made / "creative.json"
        self.creative.write_text(json.dumps({"type": "creative", "version": 1, "outputs": [
            {"file": "outputs/new-701.png", "media": "image", "derived_from": ["701"], "status": "ready"},
            {"file": "outputs/draft.png", "media": "image", "derived_from": ["702"], "status": "rejected"}]}))

    def propose(self, images=None, changes=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                ad_images_propose(argparse.Namespace(images=images, changes=changes and json.dumps(changes),
                                                     rationale="agreed"))
            except CommandError:
                return None, err.getvalue()
        return json.loads((self.result / "result.json").read_text()), out.getvalue()

    def test_a_new_image_takes_the_place_of_what_it_was_made_from_in_every_ad(self):
        saved, said = self.propose(images=str(self.creative))
        self.assertIsNotNone(saved, said)
        plan = saved["proposal"]
        self.assertEqual(plan["kind"], "ad-images")
        self.assertEqual([(c["ad_id"], c["action"], c["old_asset_id"], c["new_image"]) for c in plan["changes"]],
                         [("100", "replace", "701", "images/new-701.png"), ("200", "replace", "701", "images/new-701.png")])
        self.assertEqual(saved["files"], ["images/new-701.png"])
        self.assertTrue((self.result / "images" / "new-701.png").is_file())

    def test_any_edit_can_be_given(self):
        saved, said = self.propose(images=str(self.creative), changes=[
            {"ad_id": "200", "old_asset_id": "", "new_image": "new-701.png"},
            {"ad_id": "100", "old_asset_id": "702", "new_image": ""}])
        self.assertIsNotNone(saved, said)
        self.assertEqual([(c["ad_id"], c["action"], c["new_image"]) for c in saved["proposal"]["changes"]],
                         [("200", "add", "images/new-701.png"), ("100", "remove", "")])

    def test_problems_save_nothing(self):
        saved, err = self.propose(images=str(self.creative), changes=[
            {"ad_id": "100", "old_asset_id": "999", "new_image": "new-701.png"},
            {"ad_id": "100", "old_asset_id": "701", "new_image": "draft.png"},
            {"ad_id": "300", "old_asset_id": "701", "new_image": ""}])
        self.assertIsNone(saved)
        for expected in ("the ad has no image 999", "draft.png is not a ready image", "#3 (ad 300): not an ad"):
            self.assertIn(expected, err)


class ImageSetTests(Account):
    def test_the_chosen_images_are_downloaded_with_their_asset_ids(self):
        self.pull("creative_image_inventory", "2026-12-09", "2026-12-15", LIVE, run="20261216T070000")
        here = os.getcwd()
        os.chdir(self.data)
        self.addCleanup(os.chdir, here)
        opened = []

        class Response(io.BytesIO):
            pass

        def urlopen(url, timeout):
            opened.append(url)
            return Response(png(1200, 628))

        with patch("urllib.request.urlopen", urlopen), contextlib.redirect_stdout(io.StringIO()):
            image_set(argparse.Namespace(assets="701"))
        doc = json.loads(next(self.data.glob("image-sets/*/image-set.json")).read_text())
        self.assertEqual(doc["type"], "image-set")
        self.assertEqual([(i["id"], i["file"], i["width"]) for i in doc["images"]], [("701", "images/701.png", 1200)])
        self.assertIn("in 2 ads", doc["images"][0]["notes"])
        self.assertEqual(opened, ["https://tpc.googlesyndication.com/701.png"])


class FakeClient:
    """Uploads give asset 9000, 9001, ...; ad updates are recorded, or fail for the ads named."""

    def __init__(self, rows, failing_ads=()):
        self.rows, self.failing_ads = rows, set(failing_ads)
        self.uploads, self.updates = [], []
        self.enums = NS(MimeTypeEnum=NS(IMAGE_PNG="PNG", IMAGE_JPEG="JPEG"))

    def get_service(self, name):
        if name == "GoogleAdsService":
            return NS(search=lambda customer_id, query: self.rows)
        if name == "AssetService":
            return NS(mutate_assets=self._upload)
        return NS(ad_path=lambda account, ad: f"customers/{account}/ads/{ad}", mutate_ads=self._update)

    def get_type(self, name):
        if name == "AssetOperation":
            return NS(create=NS(name="", image_asset=NS(data=b"", mime_type="")))
        if name == "AdImageAsset":
            return NS(asset="")
        return NS(update=NS(resource_name="", app_ad=NS(images=[])), update_mask=NS(CopyFrom=lambda mask: None))

    def _upload(self, customer_id, operations):
        self.uploads.append(operations[0].create.name)
        return NS(results=[NS(resource_name=f"customers/{customer_id}/assets/{8999 + len(self.uploads)}")])

    def _update(self, customer_id, operations):
        resource = operations[0].update.resource_name
        if resource.rsplit("/", 1)[-1] in self.failing_ads:
            raise RuntimeError("policy")
        self.updates.append((resource, [image.asset for image in operations[0].update.app_ad.images]))


def ad_row(group, ad, assets):
    return NS(campaign=NS(id=1), ad_group=NS(id=group),
              ad_group_ad=NS(status=NS(name="ENABLED"), ad=NS(id=ad, app_ad=NS(images=[
                  NS(asset=f"customers/{ACCOUNT}/assets/{asset}") for asset in assets]))))


class ImageInfoTests(unittest.TestCase):
    def test_png_and_jpeg_are_read_and_anything_else_or_too_big_is_refused(self):
        jpeg = b"\xff\xd8" + b"\xff\xc0" + (17).to_bytes(2, "big") + b"\x08" + (628).to_bytes(2, "big") \
            + (1200).to_bytes(2, "big") + b"\0" * 12
        self.assertEqual(ad_images.image_info(jpeg, "a.jpg")["width"], 1200)
        self.assertEqual(ad_images.image_info(png(300, 300), "a.png")["mime"], "IMAGE_PNG")
        with self.assertRaisesRegex(ApplyError, "not a PNG or JPEG"):
            ad_images.image_info(b"GIF89a", "a.gif")
        with self.assertRaisesRegex(ApplyError, "up to 5 MB"):
            ad_images.image_info(png(300, 300) + b"\0" * 5_000_000, "big.png")


class ApplyTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "new.png"
        self.file.write_bytes(png(1200, 628))

    def run_apply(self, changes, rows, failing_ads=(), prior=None):
        plan = {"kind": "ad-images", "customer_id": ACCOUNT, "changes": changes, "files": {"images/new.png": str(self.file)},
                **({"apply_results": prior} if prior else {})}
        client, report = FakeClient(rows, failing_ads), Reports()
        receipts, complete, _ = ad_images.apply(client, plan, {"google_ads_customer_id": ACCOUNT}, report)
        return receipts, complete, client, report

    def edit(self, ad, action, old, new="images/new.png"):
        return {"ad_id": str(ad), "action": action, "old_asset_id": old, "new_image": new if action != "remove" else ""}

    def test_an_image_used_in_two_ads_is_uploaded_once_and_a_failed_ad_holds_back_only_itself(self):
        rows = [ad_row(10, 100, ["701", "702"]), ad_row(20, 200, ["701"]), ad_row(30, 300, ["703"])]
        changes = [self.edit(100, "replace", "701"), self.edit(200, "replace", "701"), self.edit(300, "add", ""),
                   self.edit(100, "remove", "702")]
        receipts, complete, client, report = self.run_apply(changes, rows, failing_ads={"300"})
        self.assertEqual(len(client.uploads), 1)
        self.assertEqual(client.updates[0], (f"customers/{ACCOUNT}/ads/100", [f"customers/{ACCOUNT}/assets/9000"]))
        self.assertEqual([r["status"] for r in receipts], ["ok", "ok", "error", "ok"])
        self.assertFalse(complete)
        self.assertEqual(report.written[0][0]["status"], "pending")

    def test_an_ad_without_the_old_image_sends_nothing_for_it(self):
        receipts, _, client, _ = self.run_apply([self.edit(100, "replace", "999")], [ad_row(10, 100, ["701"])])
        self.assertEqual([r["status"] for r in receipts], ["failed"])
        self.assertEqual(client.uploads, [])

    def test_an_image_changed_after_approval_is_refused(self):
        change = dict(self.edit(100, "replace", "701"), image_sha256="0" * 64)
        with self.assertRaisesRegex(ApplyError, "changed after it was approved"):
            self.run_apply([change], [ad_row(10, 100, ["701"])])

    def test_a_retry_sends_only_what_is_not_live(self):
        rows = [ad_row(10, 100, ["701"]), ad_row(20, 200, ["701"])]
        prior = [{"change_index": 1, "ad_id": "100", "status": "ok"}]
        receipts, complete, client, _ = self.run_apply([self.edit(100, "replace", "701"), self.edit(200, "replace", "701")],
                                                       rows, prior=prior)
        self.assertTrue(complete)
        self.assertEqual([update[0] for update in client.updates], [f"customers/{ACCOUNT}/ads/200"])


if __name__ == "__main__":
    unittest.main()

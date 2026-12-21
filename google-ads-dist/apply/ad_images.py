"""Apply an approved ad-images proposal: add, replace or take out images of app ads.

A change is {ad_id, ad_group_id, action (add, replace or remove), old_asset_id, new_image (a file the proposal
lists), image_sha256}. The rules are Google's and the account's: PNG or JPEG up to 5 MB, an app ad has at most 20
images and none twice, excluded campaigns are not touched. Google checks the image's shape when it is uploaded.
`edit` and `image_info` are shared with ad-images-propose.

An ad is one update: if one of its changes fails, none of its changes are sent, and other ads go ahead. Each ad is
reported pending before its images are uploaded, so a run that stops part-way never leaves a change looking unsent.
An image used in several ads is uploaded once. A retry skips changes already live.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from collections import defaultdict

from .main import ApplyError, Report, done, plan_file, summary_table

MAX_BYTES = 5_000_000
MOST = 20
ACTIONS = ("add", "replace", "remove")
JPEG_FRAMES = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
SELECT = ("SELECT campaign.id, ad_group.id, ad_group_ad.ad.id, ad_group_ad.status, ad_group_ad.ad.app_ad.images"
          " FROM ad_group_ad")


def image_info(data: bytes, name: str) -> dict:
    """Type, size and dimensions of a PNG or JPEG; ApplyError for anything Google won't take."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        info = {"width": int.from_bytes(data[16:20], "big"), "height": int.from_bytes(data[20:24], "big"),
                "mime": "IMAGE_PNG"}
    elif data.startswith(b"\xff\xd8"):
        info = _jpeg_info(data, name)
    else:
        raise ApplyError(f"{name} is not a PNG or JPEG")
    if len(data) > MAX_BYTES:
        raise ApplyError(f"{name} is {len(data) / 1e6:.1f} MB; Google takes images up to 5 MB")
    return {**info, "bytes": len(data)}


def _jpeg_info(data: bytes, name: str) -> dict:
    """A JPEG's dimensions, from its first frame header."""
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker, i = data[i + 1], i + 2
        if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
            continue
        length = int.from_bytes(data[i:i + 2], "big")
        if length < 2 or i + length > len(data):
            break
        if marker in JPEG_FRAMES:
            return {"width": int.from_bytes(data[i + 5:i + 7], "big"), "height": int.from_bytes(data[i + 3:i + 5], "big"),
                    "mime": "IMAGE_JPEG"}
        i += length
    raise ApplyError(f"could not read the size of the JPEG {name}")


def edit(images: list[str], changes: list[dict]) -> tuple[list[str], list[str]]:
    """An ad's image asset ids after the changes (a new image as `new:<file>`), and what stops them."""
    after, errors = list(images), []
    for change in changes:
        old, action = str(change.get("old_asset_id") or ""), change.get("action")
        new = f"new:{change.get('new_image')}"
        if action == "add":
            after.append(new)
        elif old not in after:
            errors.append(f"the ad has no image {old} (now: {', '.join(after) or 'none'})")
        elif action == "replace":
            after[after.index(old)] = new
        else:
            after.remove(old)
    if len(after) > MOST:
        errors.append(f"it would have {len(after)} images; an app ad has at most {MOST}")
    errors += [f"it would have image {image} twice" for image in sorted({i for i in after if after.count(i) > 1})]
    return after, errors


def rule_errors(change: dict) -> list[str]:
    action = change.get("action")
    if action not in ACTIONS:
        return [f"action must be add, replace or remove, not {action or 'empty'}"]
    if action != "add" and not str(change.get("old_asset_id") or "").isdigit():
        return ["old_asset_id must be the number of an image in the ad"]
    if action != "remove" and not change.get("new_image"):
        return ["new_image is missing"]
    return []


def apply(client, plan: dict, profile: dict, report: Report) -> tuple[list[dict], bool, str]:
    account = profile["google_ads_customer_id"]
    waiting = _waiting(plan)
    files = {name: _image(plan, name, digest) for name, digest in
             {(c["new_image"], c.get("image_sha256", "")) for _, c in waiting if c.get("action") != "remove"}}
    live = _live_ads(client.get_service("GoogleAdsService"), account, waiting)
    ready, outcomes = _checked(waiting, live, profile)
    uploaded: dict[str, str] = {}
    for ad_id, changes, after in ready:
        report.write(_receipts(plan, waiting, {**outcomes, **{i: _receipt(i, c, "pending") for i, c in changes}}))
        outcomes.update(_update(client, account, ad_id, changes, after, files, uploaded))
    receipts = _receipts(plan, waiting, outcomes)
    complete = len(done(receipts, "change_index")) == len(plan["changes"])
    return receipts, complete, summary_table(receipts, ("ad_id", "action", "old_asset_id", "new_image"))


def _waiting(plan: dict) -> list[tuple[int, dict]]:
    """(change number, change) for each change not live yet, each one well formed."""
    live = done(plan.get("apply_results") or [], "change_index")
    waiting = [(index, change) for index, change in enumerate(plan.get("changes") or [], 1) if str(index) not in live]
    if not waiting:
        raise ApplyError("no change in the proposal is waiting to go live")
    errors = [f"#{index}: {error}" for index, change in waiting for error in rule_errors(change)]
    if errors:
        raise ApplyError("fix these and approve the proposal again: " + "; ".join(errors))
    return waiting


def _checked(waiting: list[tuple[int, dict]], live: dict[str, dict], profile: dict) -> tuple[list, dict[int, dict]]:
    """The ads whose changes pass, with their images after them; a failed receipt for each change of the others."""
    excluded = {str(item) for item in profile.get("goals", {}).get("excluded_entities", [])}
    by_ad: dict[str, list[tuple[int, dict]]] = defaultdict(list)
    for index, change in waiting:
        by_ad[str(change["ad_id"])].append((index, change))
    ready, failed = [], {}
    for ad_id, changes in by_ad.items():
        problems = _ad_errors(live.get(ad_id), changes, excluded)
        after, more = edit(live[ad_id]["images"], [c for _, c in changes]) if not problems else ([], [])
        if problems or more:
            failed.update({i: _receipt(i, c, "failed", error=f"ad {ad_id}: " + "; ".join(problems or more))
                           for i, c in changes})
        else:
            ready.append((ad_id, changes, after))
    return ready, failed


def _image(plan: dict, name: str, digest: str) -> dict:
    data = plan_file(plan, name).read_bytes()
    if digest and hashlib.sha256(data).hexdigest() != digest:
        raise ApplyError(f"{name} changed after it was approved")
    return {"data": data, **image_info(data, name)}


def _live_ads(service, account: str, waiting: list[tuple[int, dict]]) -> dict[str, dict]:
    ids = sorted({str(change.get("ad_id", "")) for _, change in waiting})
    if not all(ad.isdigit() for ad in ids):
        raise ApplyError("every change must name its ad by its number (ad_id)")
    query = f"{SELECT} WHERE ad_group_ad.ad.id IN ({', '.join(ids)}) AND ad_group_ad.status != 'REMOVED'"
    try:
        rows = list(service.search(customer_id=account, query=query))
    except Exception as exc:
        raise ApplyError(f"could not read the ads: {_message(exc)}") from None
    return {str(row.ad_group_ad.ad.id): {
        "campaign_id": str(row.campaign.id), "ad_group_id": str(row.ad_group.id),
        "enabled": row.ad_group_ad.status.name == "ENABLED",
        "images": [str(image.asset).rsplit("/", 1)[-1] for image in row.ad_group_ad.ad.app_ad.images]} for row in rows}


def _ad_errors(ad: dict | None, changes: list[tuple[int, dict]], excluded: set[str]) -> list[str]:
    if ad is None:
        return ["the ad is removed or not found"]
    if not ad["enabled"]:
        return ["the ad is not enabled"]
    if ad["campaign_id"] in excluded:
        return ["its campaign is excluded by the account's rules"]
    if any(str(change.get("ad_group_id") or ad["ad_group_id"]) != ad["ad_group_id"] for _, change in changes):
        return [f"the ad is in ad group {ad['ad_group_id']}, not the one approved"]
    return []


def _update(client, account: str, ad_id: str, changes: list[tuple[int, dict]], after: list[str], files: dict,
            uploaded: dict[str, str]) -> dict[int, dict]:
    """Upload the ad's new images (once each), then set its images; a receipt per change."""
    try:
        for name in {c["new_image"] for _, c in changes if c["action"] != "remove"} - set(uploaded):
            uploaded[name] = _upload(client, account, name, files[name])
    except Exception as exc:
        return {i: _receipt(i, c, "error", error=f"uploading an image: {_message(exc)}") for i, c in changes}
    images = [uploaded[item[4:]] if item.startswith("new:") else f"customers/{account}/assets/{item}" for item in after]
    ad_service = client.get_service("AdService")
    try:
        ad_service.mutate_ads(customer_id=account, operations=[_operation(client, ad_service.ad_path(account, ad_id),
                                                                          images)])
    except Exception as exc:
        return {i: _receipt(i, c, "error", error=f"updating the ad: {_message(exc)}") for i, c in changes}
    at = dt.datetime.now(dt.timezone.utc).isoformat()
    return {i: _receipt(i, c, "ok", new_asset=uploaded.get(c.get("new_image"), ""), executed_at=at) for i, c in changes}


def _upload(client, account: str, name: str, image: dict) -> str:
    operation = client.get_type("AssetOperation")
    operation.create.name = f"Bob {name.rsplit('/', 1)[-1]} {hashlib.sha256(image['data']).hexdigest()[:8]}"
    operation.create.image_asset.data = image["data"]
    operation.create.image_asset.mime_type = getattr(client.enums.MimeTypeEnum, image["mime"])
    response = client.get_service("AssetService").mutate_assets(customer_id=account, operations=[operation])
    return response.results[0].resource_name


def _operation(client, resource: str, images: list[str]):
    from google.protobuf.field_mask_pb2 import FieldMask  # type: ignore

    operation = client.get_type("AdOperation")
    operation.update.resource_name = resource
    for asset in images:
        image = client.get_type("AdImageAsset")
        image.asset = asset
        operation.update.app_ad.images.append(image)
    mask = FieldMask()
    mask.paths.append("app_ad.images")
    operation.update_mask.CopyFrom(mask)
    return operation


def _receipt(index: int, change: dict, status: str, **more) -> dict:
    return {"change_index": index, "ad_id": str(change.get("ad_id", "")), "action": change.get("action", ""),
            "old_asset_id": change.get("old_asset_id") or "", "new_image": change.get("new_image") or "",
            "status": status, **more}


def _receipts(plan: dict, waiting: list[tuple[int, dict]], outcomes: dict[int, dict]) -> list[dict]:
    """Every change's receipt: earlier ones kept, this attempt's outcome over them."""
    receipts = {int(r["change_index"]): r for r in plan.get("apply_results") or []
                if isinstance(r, dict) and str(r.get("change_index", "")).isdigit()}
    for index, change in waiting:
        receipts[index] = outcomes.get(index) or receipts.get(index) or _receipt(index, change, "not_sent")
    return [receipts[index] for index in sorted(receipts)]


def _message(exc: Exception) -> str:
    failure = getattr(exc, "failure", None)
    return "; ".join(str(e.message) for e in failure.errors) if failure is not None else str(exc)

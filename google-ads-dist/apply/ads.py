"""Apply an approved ads proposal: add, replace or take out headlines, descriptions, images and videos of app ads.

A change is {ad_id, ad_group_id, field (HEADLINE, DESCRIPTION, IMAGE or VIDEO), action (add, replace or remove),
old, new, source}. For text, old and new are the text. For an image or video, old is the asset id in the ad and new
is a new image file the proposal lists (images/<name>), a YouTube video (youtube:<id>) or an asset the account has
(asset:<id>). `source` says where the new text or media came from: given (by the person), written (by the agent) or
made (by a plugin, from what the person gave).

The rules are Google's and the account's, nothing else: headlines up to 30 characters and descriptions up to 90; an
app ad keeps 1 to 5 of each, at most 20 images and 20 videos, none twice; text with one of the account's protected
names keeps it; excluded campaigns are not touched. `rule_errors` and `edit` are shared with ads-propose.

An ad is one update: if one of its changes fails a check, none of its changes are sent, and other ads go ahead.
New images and videos are created once, however many ads use them, then each ad is updated.
"""

from __future__ import annotations

import datetime as dt
import unicodedata
from collections import defaultdict

from . import mutations
from .main import ApplyError, Report, done, summary_table

LIMITS = {"HEADLINE": 30, "DESCRIPTION": 90}
MOST = {"HEADLINE": 5, "DESCRIPTION": 5, "IMAGE": 20, "VIDEO": 20}
FIELDS = tuple(MOST)
ACTIONS = ("add", "replace", "remove")
SOURCES = ("given", "written", "made")
SELECT = ("SELECT campaign.id, ad_group.id, ad_group_ad.ad.id, ad_group_ad.status, ad_group_ad.ad.app_ad.headlines,"
          " ad_group_ad.ad.app_ad.descriptions, ad_group_ad.ad.app_ad.images, ad_group_ad.ad.app_ad.youtube_videos"
          " FROM ad_group_ad")


def canonical(text: str) -> str:
    """Text as compared for duplicates: the same letters, case and spacing aside."""
    return " ".join(unicodedata.normalize("NFKC", str(text)).casefold().split())


def rule_errors(change: dict, protected_names: list[str]) -> list[str]:
    """What is wrong with one change on its own."""
    field, action = str(change.get("field", "")), str(change.get("action", ""))
    if field not in FIELDS:
        return [f"field must be one of {', '.join(FIELDS)}, not {field or 'empty'}"]
    if action not in ACTIONS:
        return ["give old to take out, new to add, or both to replace"]
    old, new = str(change.get("old") or ""), str(change.get("new") or "")
    errors = [] if action == "add" or field in LIMITS or old.isdigit() else [
        f"old must be the asset id of the {field.lower()} in the ad, not {old!r}"]
    if action == "remove":
        return errors
    if change.get("source") not in SOURCES:
        errors.append(f"source must be {', '.join(SOURCES)}: who gave or made the new {field.lower()}")
    if field in LIMITS:
        return errors + _text_errors(field, action, old, new, protected_names)
    return errors + _media_errors(field, new)


def _text_errors(field: str, action: str, old: str, new: str, protected_names: list[str]) -> list[str]:
    errors = []
    if new != new.strip() or not 1 <= len(new) <= LIMITS[field]:
        errors.append(f"{field.lower()}s are 1-{LIMITS[field]} characters with no spaces at the ends; this is "
                      f"{len(new)}: {new!r}")
    if action == "replace":
        kept = [name for name in protected_names if name.casefold() in old.casefold()]
        if any(name.casefold() not in new.casefold() for name in kept):
            errors.append(f"the new text must keep {', '.join(kept)}, as the text it replaces has")
        if canonical(new) == canonical(old):
            errors.append("the new text is the text it has now")
    return errors


def _media_errors(field: str, new: str) -> list[str]:
    kinds = ("images/", "asset:") if field == "IMAGE" else ("youtube:", "asset:")
    if new.startswith(kinds) and (not new.startswith("asset:") or new[6:].isdigit()):
        return []
    return [f"new {field.lower()} must start with {' or '.join(kinds)}, not {new!r}"]


def edit(ad: dict[str, list[str]], changes: list[dict]) -> tuple[dict[str, list[str]], list[str]]:
    """An ad's text, images and videos after the changes (an existing asset by its id, a new one by its ref), and
    what stops them: something to change that the ad doesn't have, too few or too many, or one twice."""
    after = {field: list(ad.get(field, [])) for field in FIELDS}
    errors = []
    for change in changes:
        field = str(change.get("field"))
        values = after.get(field, [])
        old, new = str(change.get("old") or ""), str(change.get("new") or "")
        new = new[6:] if new.startswith("asset:") else new
        if change.get("action") == "add":
            values.append(new)
        elif old not in values:
            errors.append(f"the ad has no {field.lower()} {old!r} (now: {' / '.join(values) or 'none'})")
        elif change.get("action") == "replace":
            values[values.index(old)] = new
        else:
            values.remove(old)
    touched = {str(change.get("field")) for change in changes} & set(FIELDS)   # parts left as they are aren't judged
    return after, errors + [error for field in FIELDS if field in touched for error in _count_errors(field, after[field])]


def _count_errors(field: str, values: list[str]) -> list[str]:
    """Too few or too many of one part of an ad, or one of them twice."""
    least = 1 if field in LIMITS else 0
    errors = [] if least <= len(values) <= MOST[field] else [
        f"it would have {len(values)} {field.lower()}s; an app ad has {least} to {MOST[field]}"]
    keys = [canonical(value) for value in values]
    return errors + [f"it would have the {field.lower()} {value!r} twice" for value, key in zip(values, keys)
                     if keys.count(key) > 1][:1]


def new_media(after: dict[str, list[str]]) -> set[str]:
    """The refs of images and videos an ad gets that the account doesn't have yet."""
    return {value for field in ("IMAGE", "VIDEO") for value in after.get(field, []) if not value.isdigit()}


def changed_parts(after: dict[str, list[str]], changes: list[dict]) -> dict[str, list[str]]:
    """Only the parts of an ad its changes touch: the rest are not sent, so they stay as they are in Google."""
    touched = {str(change.get("field")) for change in changes}
    return {field: values for field, values in after.items() if field in touched}


_PARTS = {"HEADLINE": ("headlines", "app_ad.headlines", "AdTextAsset"),
          "DESCRIPTION": ("descriptions", "app_ad.descriptions", "AdTextAsset"),
          "IMAGE": ("images", "app_ad.images", "AdImageAsset"),
          "VIDEO": ("youtube_videos", "app_ad.youtube_videos", "AdVideoAsset")}


def ad_operation(client, account: str, ad_id: str, after: dict[str, list[str]], names: dict[str, str]):
    """A MutateOperation setting only the parts of the ad in `after` (changed_parts): the rest stay as they are."""
    from google.protobuf.field_mask_pb2 import FieldMask  # type: ignore

    operation = client.get_type("MutateOperation")
    update = operation.ad_operation.update
    update.resource_name = f"customers/{account}/ads/{ad_id}"
    app_ad = update.app_ad
    mask = FieldMask()
    for field, (target, path, kind) in _PARTS.items():
        if field not in after:
            continue
        for value in after[field]:
            item = client.get_type(kind)
            if kind == "AdTextAsset":
                item.text = value
            else:
                item.asset = mutations.resource(account, value, names)
            getattr(app_ad, target).append(item)
        mask.paths.append(path)
    operation.ad_operation.update_mask.CopyFrom(mask)
    return operation


def apply(client, plan: dict, profile: dict, report: Report) -> tuple[list[dict], bool, str]:
    account = profile["google_ads_customer_id"]
    waiting = _waiting(plan, profile)
    live = live_ads(client, account, {str(change.get("ad_id", "")) for _, change in waiting})
    ready, outcomes = _checked(waiting, live, profile)
    found = mutations.media(plan, set().union(*(new_media(after) for _, _, after in ready)))
    pending = {i: _receipt(i, c, "pending") for _, changes, _ in ready for i, c in changes}
    report.write(_receipts(plan, waiting, {**outcomes, **pending}))
    if ready:
        outcomes.update(_send(client, account, ready, found))
    receipts = _receipts(plan, waiting, outcomes)
    complete = len(done(receipts, "change_index")) == len(plan["changes"])
    return receipts, complete, summary_table(receipts, ("ad_id", "field", "action", "old", "new"))


def live_ads(client, account: str, ids: set[str]) -> dict[str, dict]:
    """Each ad as it is in Google now: where it is, whether it is on, its text, images and videos."""
    if not ids or not all(ad.isdigit() for ad in ids):
        raise ApplyError("every change must name its ad by its number (ad_id)")
    query = f"{SELECT} WHERE ad_group_ad.ad.id IN ({', '.join(sorted(ids))}) AND ad_group_ad.status != 'REMOVED'"
    ads = {}
    for row in mutations.search(client, account, query, "the ads"):
        app_ad = row.ad_group_ad.ad.app_ad
        ads[str(row.ad_group_ad.ad.id)] = {
            "campaign_id": str(row.campaign.id), "ad_group_id": str(row.ad_group.id),
            "enabled": row.ad_group_ad.status.name == "ENABLED",
            "HEADLINE": [asset.text for asset in app_ad.headlines],
            "DESCRIPTION": [asset.text for asset in app_ad.descriptions],
            "IMAGE": [str(asset.asset).rsplit("/", 1)[-1] for asset in app_ad.images],
            "VIDEO": [str(asset.asset).rsplit("/", 1)[-1] for asset in app_ad.youtube_videos]}
    return ads


def _waiting(plan: dict, profile: dict) -> list[tuple[int, dict]]:
    """(change number, change) for each change not live yet, each one within the rules."""
    live = done(plan.get("apply_results") or [], "change_index")
    waiting = [(index, change) for index, change in enumerate(plan.get("changes") or [], 1) if str(index) not in live]
    if not waiting:
        raise ApplyError("no change in the proposal is waiting to go live")
    protected = [str(name) for name in profile.get("goals", {}).get("protected_names", [])]
    errors = [f"#{index}: {error}" for index, change in waiting for error in rule_errors(change, protected)]
    if errors:
        raise ApplyError("fix these and approve the proposal again: " + "; ".join(errors))
    return waiting


def _checked(waiting: list[tuple[int, dict]], live: dict[str, dict], profile: dict) -> tuple[list, dict[int, dict]]:
    """The ads whose changes pass, with what they become; a failed receipt for each change of the others."""
    excluded = {str(item) for item in profile.get("goals", {}).get("excluded_entities", [])}
    by_ad: dict[str, list[tuple[int, dict]]] = defaultdict(list)
    for index, change in waiting:
        by_ad[str(change["ad_id"])].append((index, change))
    ready, failed = [], {}
    for ad_id, changes in by_ad.items():
        problems = _ad_errors(live.get(ad_id), changes, excluded)
        after, more = edit(live[ad_id], [c for _, c in changes]) if not problems else ({}, [])
        if problems or more:
            failed.update({i: _receipt(i, c, "failed", error=f"ad {ad_id}: " + "; ".join(problems or more))
                           for i, c in changes})
        else:
            ready.append((ad_id, changes, changed_parts(after, [c for _, c in changes])))
    return ready, failed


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


def _send(client, account: str, ready: list, found: dict[str, dict]) -> dict[int, dict]:
    """Create the new images and videos, then update each ad on its own, a batch at a time (mutations.send); a
    receipt per change."""
    names: dict[str, str] = {}
    if found:
        operations, temporary = mutations.asset_operations(client, account, found, mutations.TempIds())
        try:
            names = mutations.created(mutations.retrying(lambda: mutations.mutate(client, account, operations)),
                                      operations, temporary)
        except Exception as exc:
            return {i: _receipt(i, c, "error", error=f"creating the images and videos: {mutations.message(exc)}")
                    for _, changes, _ in ready for i, c in changes}
    operations = [ad_operation(client, account, ad_id, after, names) for ad_id, _, after in ready]
    _, refused, unknown = mutations.send(
        client, lambda batch: mutations.mutate(client, account, batch, partial=True), operations)
    at = dt.datetime.now(dt.timezone.utc).isoformat()
    outcomes = {}
    for position, (ad_id, changes, _) in enumerate(ready):
        for index, change in changes:
            if position in refused:
                outcomes[index] = _receipt(index, change, "failed", error=f"ad {ad_id}: {refused[position]}")
            elif position in unknown:
                outcomes[index] = _receipt(index, change, "pending",
                                           error=f"Google Ads gave no clear answer; check ad {ad_id}: {unknown[position]}")
            else:
                outcomes[index] = _receipt(index, change, "ok", executed_at=at, asset=names.get(change.get("new"), ""))
    return outcomes


def _receipt(index: int, change: dict, status: str, **more) -> dict:
    return {"change_index": index, "ad_id": str(change.get("ad_id", "")), "field": change.get("field", ""),
            "action": change.get("action", ""), "old": change.get("old") or "", "new": change.get("new") or "",
            "status": status, **more}


def _receipts(plan: dict, waiting: list[tuple[int, dict]], outcomes: dict[int, dict]) -> list[dict]:
    """Every change's receipt: earlier ones kept, this attempt's outcome over them."""
    receipts = {int(r["change_index"]): r for r in plan.get("apply_results") or []
                if isinstance(r, dict) and str(r.get("change_index", "")).isdigit()}
    for index, change in waiting:
        receipts[index] = outcomes.get(index) or receipts.get(index) or _receipt(index, change, "not_sent")
    return [receipts[index] for index in sorted(receipts)]

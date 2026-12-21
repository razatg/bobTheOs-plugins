"""Apply an approved ad-text proposal: add, replace or take out headlines and descriptions of app ads.

A change is {ad_id, ad_group_id, field_type (HEADLINE or DESCRIPTION), action (add, replace or remove), old_text,
new_text}. The rules are Google's and the account's, nothing else: headlines up to 30 characters and descriptions up
to 90; an app ad keeps 1 to 5 of each, none twice; text with one of the account's protected names keeps it;
excluded campaigns are not touched. `edit` and `rule_errors` are shared with ad-text-propose, so a proposal is
checked the same way before it is saved and again on the live ads.

An ad is one update: if one of its changes fails a check, none of its changes are sent, and other ads go ahead.
Google validates the batch first (validate_only); only what it accepts is sent. A retry skips changes already live.
"""

from __future__ import annotations

import unicodedata
from collections import defaultdict

from .main import ApplyError, Report, done, summary_table

LIMITS = {"HEADLINE": 30, "DESCRIPTION": 90}
MOST = 5
ACTIONS = ("add", "replace", "remove")
SELECT = ("SELECT campaign.id, ad_group.id, ad_group_ad.ad.id, ad_group_ad.status,"
          " ad_group_ad.ad.app_ad.headlines, ad_group_ad.ad.app_ad.descriptions FROM ad_group_ad")


def canonical(text: str) -> str:
    """Text as compared for duplicates: the same letters, case and spacing aside."""
    return " ".join(unicodedata.normalize("NFKC", str(text)).casefold().split())


def rule_errors(change: dict, protected_names: list[str]) -> list[str]:
    """What is wrong with one change on its own."""
    field, action = str(change.get("field_type", "")), str(change.get("action", ""))
    if field not in LIMITS:
        return [f"field_type must be HEADLINE or DESCRIPTION, not {field or 'empty'}"]
    if action not in ACTIONS:
        return [f"action must be add, replace or remove, not {action or 'empty'}"]
    if action == "remove":
        return []
    old, new = str(change.get("old_text") or ""), str(change.get("new_text") or "")
    errors = []
    if new != new.strip() or not 1 <= len(new) <= LIMITS[field]:
        errors.append(f"{field.lower()}s are 1-{LIMITS[field]} characters with no spaces at the ends; this is "
                      f"{len(new)}: {new!r}")
    if action == "replace":
        errors += _replace_errors(old, new, protected_names)
    return errors


def _replace_errors(old: str, new: str, protected_names: list[str]) -> list[str]:
    kept = [name for name in protected_names if name.casefold() in old.casefold()]
    errors = []
    if any(name.casefold() not in new.casefold() for name in kept):
        errors.append(f"the new text must keep {', '.join(kept)}, as the text it replaces has")
    if canonical(new) == canonical(old):
        errors.append("the new text is the text it has now")
    return errors


def edit(texts: dict[str, list[str]], changes: list[dict]) -> tuple[dict[str, list[str]], list[str]]:
    """An ad's headlines and descriptions after the changes, and what stops them: text to change that the ad
    doesn't have, or an ad left outside 1-5 of each or with the same text twice."""
    after = {field: list(texts.get(field, [])) for field in LIMITS}
    errors = []
    for change in changes:
        values = after.get(str(change.get("field_type")), [])
        old, action = str(change.get("old_text") or ""), change.get("action")
        if action == "add":
            values.append(str(change.get("new_text")))
        elif old not in values:
            errors.append(f"the ad has no {str(change.get('field_type')).lower()} {old!r} (now: "
                          f"{' / '.join(values) or 'none'})")
        elif action == "replace":
            values[values.index(old)] = str(change.get("new_text"))
        else:
            values.remove(old)
    for field, values in after.items():
        label = field.lower() + "s"
        if not 1 <= len(values) <= MOST:
            errors.append(f"it would have {len(values)} {label}; an app ad has 1 to {MOST}")
        keys = [canonical(text) for text in values]
        errors += [f"it would have the {field.lower()} {text!r} twice" for text, key in zip(values, keys)
                   if keys.count(key) > 1][:1]
    return after, errors


def apply(client, plan: dict, profile: dict, report: Report) -> tuple[list[dict], bool, str]:
    account = profile["google_ads_customer_id"]
    waiting = _waiting(plan, profile)
    service = client.get_service("GoogleAdsService")
    excluded = {str(item) for item in profile.get("goals", {}).get("excluded_entities", [])}
    by_ad: dict[str, list[tuple[int, dict]]] = defaultdict(list)
    for index, change in waiting:
        by_ad[str(change.get("ad_id"))].append((index, change))
    live = _live_ads(service, account, waiting)
    operations, contexts, failures = [], [], {}
    for ad_id, changes in by_ad.items():
        errors = _ad_errors(live.get(ad_id), changes, excluded)
        texts, more = edit(live[ad_id]["texts"], [change for _, change in changes]) if not errors else ({}, [])
        if errors or more:
            failures.update({index: f"ad {ad_id}: " + "; ".join(errors or more) for index, _ in changes})
            continue
        operations.append(_operation(client, account, ad_id, texts))
        contexts.append([_receipt(index, change, "ok") for index, change in changes])
    receipts = _receipts(plan, waiting, {}, failures)
    if operations:
        accepted = _validated(client, service, account, operations, contexts, failures)
        receipts = _send(client, service, account, accepted, plan, waiting, failures, report)
    complete = len(done(receipts, "change_index")) == len(plan["changes"])
    return receipts, complete, summary_table(receipts, ("ad_id", "field_type", "action", "new_text"))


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


def _live_ads(service, account: str, waiting: list[tuple[int, dict]]) -> dict[str, dict]:
    ids = sorted({str(change.get("ad_id", "")) for _, change in waiting})
    if not all(ad.isdigit() for ad in ids):
        raise ApplyError("every change must name its ad by its number (ad_id)")
    query = f"{SELECT} WHERE ad_group_ad.ad.id IN ({', '.join(ids)}) AND ad_group_ad.status != 'REMOVED'"
    try:
        rows = list(service.search(customer_id=account, query=query))
    except Exception as exc:
        raise ApplyError(f"could not read the ads: {_error_text(exc)}") from None
    return {str(row.ad_group_ad.ad.id): {
        "campaign_id": str(row.campaign.id), "ad_group_id": str(row.ad_group.id),
        "enabled": row.ad_group_ad.status.name == "ENABLED",
        "texts": {"HEADLINE": [asset.text for asset in row.ad_group_ad.ad.app_ad.headlines],
                  "DESCRIPTION": [asset.text for asset in row.ad_group_ad.ad.app_ad.descriptions]}} for row in rows}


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


def _operation(client, account: str, ad_id: str, texts: dict[str, list[str]]):
    from google.protobuf.field_mask_pb2 import FieldMask  # type: ignore

    operation = client.get_type("AdOperation")
    operation.update.resource_name = client.get_service("AdService").ad_path(account, ad_id)
    for target, values in ((operation.update.app_ad.headlines, texts["HEADLINE"]),
                           (operation.update.app_ad.descriptions, texts["DESCRIPTION"])):
        for text in values:
            asset = client.get_type("AdTextAsset")
            asset.text = text
            target.append(asset)
    mask = FieldMask()
    mask.paths.extend(["app_ad.descriptions", "app_ad.headlines"])
    operation.update_mask.CopyFrom(mask)
    return operation


def _receipt(index: int, change: dict, status: str, **more) -> dict:
    return {"change_index": index, "ad_id": str(change.get("ad_id", "")), "field_type": change.get("field_type", ""),
            "action": change.get("action", ""), "new_text": change.get("new_text") or "", "status": status, **more}


def _request(client, account: str, operations: list, *, validate_only: bool):
    request = client.get_type("MutateGoogleAdsRequest")
    request.customer_id = account
    for ad_operation in operations:
        wrapped = client.get_type("MutateOperation")
        wrapped.ad_operation = ad_operation
        request.mutate_operations.append(wrapped)
    request.partial_failure = True
    request.validate_only = validate_only
    return request


def _validated(client, service, account: str, operations: list, contexts: list,
               failures: dict[int, str]) -> list[tuple[object, list[dict]]]:
    """The operations Google accepts in a validate-only request; nothing is changed by it."""
    try:
        response = service.mutate(request=_request(client, account, operations, validate_only=True))
    except Exception as exc:
        raise ApplyError(f"Google Ads validation failed: {_error_text(exc)}") from None
    rejected, unmapped = _operation_errors(client, response)
    if unmapped:
        raise ApplyError("Google Ads validation returned an unmapped error: " + "; ".join(unmapped))
    accepted = []
    for position, (operation, results) in enumerate(zip(operations, contexts)):
        if position in rejected:
            failures.update({result["change_index"]: rejected[position] for result in results})
        else:
            accepted.append((operation, results))
    return accepted


def _send(client, service, account: str, accepted: list, plan: dict, waiting: list,
          failures: dict[int, str], report: Report) -> list[dict]:
    """Send the accepted operations, reporting them pending first; an unclear answer leaves them pending."""
    sending = {result["change_index"]: dict(result, status="pending") for _, results in accepted for result in results}
    report.write(_receipts(plan, waiting, sending, failures))
    if not accepted:
        return _receipts(plan, waiting, {}, failures)
    try:
        response = service.mutate(request=_request(client, account, [op for op, _ in accepted], validate_only=False))
        rejected, unmapped = _operation_errors(client, response)
    except Exception as exc:
        rejected, unmapped = {}, [_error_text(exc)]
    if unmapped:
        for receipt in sending.values():
            receipt["error"] = "Google Ads gave no clear answer; check the ad: " + "; ".join(unmapped)
        return _receipts(plan, waiting, sending, failures)
    live = {}
    for position, (_, results) in enumerate(accepted):
        for result in results:
            if position in rejected:
                failures[result["change_index"]] = rejected[position]
            else:
                live[result["change_index"]] = result
    return _receipts(plan, waiting, live, failures)


def _receipts(plan: dict, waiting: list[tuple[int, dict]], outcomes: dict[int, dict],
              failures: dict[int, str]) -> list[dict]:
    """Every change's receipt: earlier ones kept, this attempt's outcome over them."""
    receipts = {int(r["change_index"]): r for r in plan.get("apply_results") or []
                if isinstance(r, dict) and str(r.get("change_index", "")).isdigit()}
    for index, change in waiting:
        if index in outcomes:
            receipts[index] = outcomes[index]
        elif index in failures:
            receipts[index] = _receipt(index, change, "failed", error=failures[index])
        else:
            receipts.setdefault(index, _receipt(index, change, "not_sent"))
    return [receipts[index] for index in sorted(receipts)]


def _operation_errors(client, response) -> tuple[dict[int, str], list[str]]:
    mapped: dict[int, list[str]] = defaultdict(list)
    unmapped = []
    for error in _partial_errors(client, response):
        location = getattr(error, "location", None)
        index = next((int(getattr(e, "index", 0)) for e in getattr(location, "field_path_elements", []) or []
                      if getattr(e, "field_name", "") == "mutate_operations"), None)
        detail = str(getattr(error, "message", "Google Ads rejected the operation"))
        code = str(getattr(error, "error_code", "") or "").strip()
        detail += f" [code={code}]" if code else ""
        if index is None:
            unmapped.append(detail)
        else:
            mapped[index].append(detail)
    return {index: "; ".join(messages) for index, messages in mapped.items()}, unmapped


def _partial_errors(client, response) -> list:
    status = getattr(response, "partial_failure_error", None)
    if not status or not int(getattr(status, "code", 0) or 0):
        return []
    failure_type = type(client.get_type("GoogleAdsFailure"))
    return [error for detail in getattr(status, "details", []) for error in failure_type.deserialize(detail.value).errors]


def _error_text(exc: Exception) -> str:
    failure = getattr(exc, "failure", None)
    if failure is None:
        return str(exc)
    messages = [str(error.message) for error in failure.errors]
    request_id = str(getattr(exc, "request_id", "") or "").strip()
    return "; ".join(messages + ([f"request_id={request_id}"] if request_id else []))

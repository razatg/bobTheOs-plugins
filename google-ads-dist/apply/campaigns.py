"""Apply an approved campaign proposal: new app campaigns, new ad groups in campaigns the account has, and changes to
campaigns and ad groups (status, name, end date, locations, languages, conversion goals).

A proposal's changes are items of three types, as campaign-propose writes them:
  new_campaign   name, subtype, app_id, app_store, goal, target_cpa or target_roas, daily_budget, locations,
                 languages, conversion_actions, start, end, status, and its ad_groups (each with its ad)
  new_ad_group   campaign_id, name, status, ad {headlines, descriptions, images, videos}
  change         level (campaign or ad_group), id, campaign_id, set {status, name, end}, before {the same, as they
                 were}, locations and languages {add, remove}, conversion_actions (the new list)

The items of one campaign are one unit, sent in one request: all of it goes in or none of it does. Other campaigns
go ahead. New images and videos are created first, once each. A retry is safe: a new campaign or ad group whose name
is already there is taken as made, and a change whose campaign or ad group already looks as approved is taken as
done. A change whose campaign or ad group no longer looks as it did when proposed is not sent.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict

from . import mutations
from .main import ApplyError, Report, done, summary_table

STATUSES = ("ENABLED", "PAUSED")
SUBTYPES = ("APP_CAMPAIGN", "APP_CAMPAIGN_FOR_ENGAGEMENT")
STORES = ("GOOGLE_APP_STORE", "APPLE_APP_STORE")
TARGET_CPA = ("OPTIMIZE_INSTALLS_TARGET_INSTALL_COST", "OPTIMIZE_IN_APP_CONVERSIONS_TARGET_INSTALL_COST",
              "OPTIMIZE_IN_APP_CONVERSIONS_TARGET_CONVERSION_COST")
GOALS = {**{goal: "target_cpa" for goal in TARGET_CPA},
         "OPTIMIZE_RETURN_ON_ADVERTISING_SPEND": "target_roas",
         "OPTIMIZE_INSTALLS_WITHOUT_TARGET_INSTALL_COST": "maximize_conversions",
         "OPTIMIZE_IN_APP_CONVERSIONS_WITHOUT_TARGET_CPA": "maximize_conversions",
         "OPTIMIZE_TOTAL_VALUE_WITHOUT_TARGET_ROAS": "maximize_conversion_value"}
AD_KEYS = {"headlines": "HEADLINE", "descriptions": "DESCRIPTION", "images": "IMAGE", "videos": "VIDEO"}


# --- operations: shared with campaign-propose, which sends them with validate_only ---

def unit_operations(client, account: str, items: list[tuple[int, dict]], names: dict[str, str],
                    ids: mutations.TempIds) -> list[tuple[object, int]]:
    """(MutateOperation, item number) for every item of one unit."""
    operations = []
    for index, item in items:
        build = {"new_campaign": _new_campaign, "new_ad_group": _new_ad_group, "change": _change}[item["type"]]
        operations += [(operation, index) for operation in build(client, account, item, names, ids)]
    return operations


def _new_campaign(client, account: str, item: dict, names: dict[str, str], ids: mutations.TempIds) -> list:
    enums = client.enums
    budget_op = client.get_type("MutateOperation")
    budget = budget_op.campaign_budget_operation.create
    budget.resource_name = f"customers/{account}/campaignBudgets/{ids.next()}"
    budget.name = f"{item['name']} budget"
    budget.amount_micros = round(float(item["daily_budget"]) * 1_000_000)
    budget.delivery_method = enums.BudgetDeliveryMethodEnum.STANDARD
    budget.explicitly_shared = False
    campaign_op = client.get_type("MutateOperation")
    campaign = campaign_op.campaign_operation.create
    campaign.resource_name = f"customers/{account}/campaigns/{ids.next()}"
    campaign.name = item["name"]
    campaign.status = getattr(enums.CampaignStatusEnum, item["status"])
    campaign.advertising_channel_type = enums.AdvertisingChannelTypeEnum.MULTI_CHANNEL
    campaign.advertising_channel_sub_type = getattr(enums.AdvertisingChannelSubTypeEnum, item["subtype"])
    campaign.campaign_budget = budget.resource_name
    campaign.contains_eu_political_advertising = \
        enums.EuPoliticalAdvertisingStatusEnum.DOES_NOT_CONTAIN_EU_POLITICAL_ADVERTISING
    setting = campaign.app_campaign_setting
    setting.app_id = item["app_id"]
    setting.app_store = getattr(enums.AppCampaignAppStoreEnum, item["app_store"])
    setting.bidding_strategy_goal_type = getattr(enums.AppCampaignBiddingStrategyGoalTypeEnum, item["goal"])
    _bidding(client, campaign, item)
    _dates(campaign, item)
    campaign.selective_optimization.conversion_actions.extend(
        f"customers/{account}/conversionActions/{action}" for action in item.get("conversion_actions") or [])
    operations = [budget_op, campaign_op, *_criteria(client, campaign.resource_name, item.get("locations") or [],
                                                     item.get("languages") or [])]
    for group in item.get("ad_groups") or []:
        operations += _ad_group_operations(client, account, campaign.resource_name, group, names, ids)
    return operations


def _bidding(client, campaign, item: dict) -> None:
    how = GOALS[item["goal"]]
    if how == "target_cpa":
        campaign.target_cpa.target_cpa_micros = round(float(item["target_cpa"]) * 1_000_000)
    elif how == "target_roas":
        campaign.target_roas.target_roas = float(item["target_roas"])
    else:
        getattr(campaign, how)._pb.SetInParent()


def _dates(campaign, item: dict) -> None:
    if item.get("start"):
        campaign.start_date_time = f"{item['start']} 00:00:00"
    if item.get("end"):
        campaign.end_date_time = f"{item['end']} 23:59:59"


def _criteria(client, campaign: str, locations: list[str], languages: list[str]) -> list:
    operations = []
    for kind, values in (("location", locations), ("language", languages)):
        for value in values:
            operation = client.get_type("MutateOperation")
            criterion = operation.campaign_criterion_operation.create
            criterion.campaign = campaign
            if kind == "location":
                criterion.location.geo_target_constant = f"geoTargetConstants/{value}"
            else:
                criterion.language.language_constant = f"languageConstants/{value}"
            operations.append(operation)
    return operations


def _new_ad_group(client, account: str, item: dict, names: dict[str, str], ids: mutations.TempIds) -> list:
    return _ad_group_operations(client, account, f"customers/{account}/campaigns/{item['campaign_id']}", item,
                                names, ids)


def _ad_group_operations(client, account: str, campaign: str, group: dict, names: dict[str, str],
                         ids: mutations.TempIds) -> list:
    group_op = client.get_type("MutateOperation")
    ad_group = group_op.ad_group_operation.create
    ad_group.resource_name = f"customers/{account}/adGroups/{ids.next()}"
    ad_group.name = group["name"]
    ad_group.campaign = campaign
    ad_group.status = getattr(client.enums.AdGroupStatusEnum, group["status"])
    ad_op = client.get_type("MutateOperation")
    ad = ad_op.ad_group_ad_operation.create
    ad.ad_group = ad_group.resource_name
    ad.status = client.enums.AdGroupAdStatusEnum.ENABLED
    app_ad = ad.ad.app_ad
    for key, kind, target in (("headlines", "AdTextAsset", app_ad.headlines),
                              ("descriptions", "AdTextAsset", app_ad.descriptions),
                              ("images", "AdImageAsset", app_ad.images), ("videos", "AdVideoAsset", app_ad.youtube_videos)):
        for entry in group["ad"].get(key) or []:
            value = client.get_type(kind)
            if kind == "AdTextAsset":
                value.text = entry["text"]
            else:
                value.asset = mutations.resource(account, entry["ref"], names)
            target.append(value)
    return [group_op, ad_op]


def _change(client, account: str, item: dict, names: dict[str, str], ids: mutations.TempIds) -> list:
    from google.protobuf.field_mask_pb2 import FieldMask  # type: ignore

    level, wanted = item["level"], item.get("set") or {}
    operations = []
    paths = [key if key != "end" else "end_date_time" for key in ("status", "name", "end") if key in wanted]
    if level == "campaign" and item.get("conversion_actions") is not None:
        paths.append("selective_optimization.conversion_actions")
    if paths:
        operation = client.get_type("MutateOperation")
        target = getattr(operation, f"{level}_operation")
        update = target.update
        update.resource_name = f"customers/{account}/{'campaigns' if level == 'campaign' else 'adGroups'}/{item['id']}"
        _set(client, account, update, level, item, wanted)
        mask = FieldMask()
        mask.paths.extend(paths)
        target.update_mask.CopyFrom(mask)
        operations.append(operation)
    if level == "campaign":
        operations += _criteria_changes(client, account, item)
    return operations


def _set(client, account: str, update, level: str, item: dict, wanted: dict) -> None:
    status_enum = client.enums.CampaignStatusEnum if level == "campaign" else client.enums.AdGroupStatusEnum
    if "status" in wanted:
        update.status = getattr(status_enum, wanted["status"])
    if "name" in wanted:
        update.name = wanted["name"]
    if wanted.get("end"):
        update.end_date_time = f"{wanted['end']} 23:59:59"
    if level == "campaign" and item.get("conversion_actions") is not None:
        update.selective_optimization.conversion_actions.extend(
            f"customers/{account}/conversionActions/{action}" for action in item["conversion_actions"])


def _criteria_changes(client, account: str, item: dict) -> list:
    campaign = f"customers/{account}/campaigns/{item['id']}"
    adds = {key: (item.get(key) or {}).get("add") or [] for key in ("locations", "languages")}
    operations = _criteria(client, campaign, adds["locations"], adds["languages"])
    for key in ("locations", "languages"):
        for value in (item.get(key) or {}).get("remove") or []:
            operation = client.get_type("MutateOperation")
            operation.campaign_criterion_operation.remove = f"customers/{account}/campaignCriteria/{item['id']}~{value}"
            operations.append(operation)
    return operations


def media_refs(item: dict) -> set[str]:
    """The new images and videos an item's ads use."""
    groups = item.get("ad_groups") or ([item] if item["type"] == "new_ad_group" else [])
    return {entry["ref"] for group in groups for key in ("images", "videos") for entry in group["ad"].get(key) or []
            if not entry["ref"].startswith("asset:")}


def units(items: list[tuple[int, dict]]) -> list[list[tuple[int, dict]]]:
    """The items grouped as they are sent: a new campaign alone, the rest by the campaign they are in."""
    grouped: dict[str, list[tuple[int, dict]]] = defaultdict(list)
    for index, item in items:
        key = f"new:{index}" if item["type"] == "new_campaign" else str(item.get("campaign_id"))
        grouped[key].append((index, item))
    return list(grouped.values())


# --- apply ---

def apply(client, plan: dict, profile: dict, report: Report) -> tuple[list[dict], bool, str]:
    account = profile["google_ads_customer_id"]
    waiting = _waiting(plan)
    state = _live(client, account, waiting)
    ready, outcomes = _checked(waiting, state, profile)
    found = mutations.media(plan, set().union(*(media_refs(item) for _, item in ready)))
    report.write(_receipts(plan, waiting, {**outcomes, **{i: _receipt(i, item, "pending") for i, item in ready}}))
    names, failed = _assets(client, account, found)
    if failed:
        outcomes.update({i: _receipt(i, item, "error", error=failed) for i, item in ready})
        ready = []
    for unit in units(ready):
        outcomes.update(_send(client, account, unit, names))
        report.write(_receipts(plan, waiting, {**{i: _receipt(i, item, "pending") for i, item in ready}, **outcomes}))
    receipts = _receipts(plan, waiting, outcomes)
    complete = len(done(receipts, "change_index")) == len(plan["changes"])
    return receipts, complete, summary_table(receipts, ("type", "name", "campaign", "id"))


def _waiting(plan: dict) -> list[tuple[int, dict]]:
    live = done(plan.get("apply_results") or [], "change_index")
    waiting = [(index, item) for index, item in enumerate(plan.get("changes") or [], 1) if str(index) not in live]
    if not waiting:
        raise ApplyError("no change in the proposal is waiting to go live")
    errors = [f"#{index}: {error}" for index, item in waiting for error in item_errors(item)]
    if errors:
        raise ApplyError("fix these and approve the proposal again: " + "; ".join(errors))
    return waiting


def item_errors(item: dict) -> list[str]:
    """What is wrong with an item's form; the rest is Google's and the live account's to say."""
    kind = item.get("type")
    if kind == "new_campaign":
        return _campaign_errors(item) + [e for group in item.get("ad_groups") or [] for e in _group_errors(group)]
    if kind == "new_ad_group":
        return ([] if str(item.get("campaign_id", "")).isdigit() else ["campaign_id is missing"]) + _group_errors(item)
    if kind == "change":
        return _change_errors(item)
    return [f"type must be new_campaign, new_ad_group or change, not {kind or 'empty'}"]


def _campaign_errors(item: dict) -> list[str]:
    errors = [] if str(item.get("name") or "").strip() else ["the campaign has no name"]
    errors += [f"{key} must be one of {', '.join(allowed)}" for key, allowed in
               (("status", STATUSES), ("subtype", SUBTYPES), ("app_store", STORES), ("goal", tuple(GOALS)))
               if item.get(key) not in allowed]
    how = GOALS.get(item.get("goal"), "")
    if how in ("target_cpa", "target_roas") and not _positive(item.get(how)):
        errors.append(f"goal {item.get('goal')} needs {how} above 0")
    if not _positive(item.get("daily_budget")):
        errors.append("daily_budget must be above 0")
    if not item.get("app_id"):
        errors.append("app_id is missing")
    return errors


def _group_errors(group: dict) -> list[str]:
    errors = [] if str(group.get("name") or "").strip() else ["an ad group has no name"]
    if group.get("status") not in STATUSES:
        errors.append(f"ad group {group.get('name')!r}: status must be ENABLED or PAUSED")
    if not isinstance(group.get("ad"), dict) or not set(group["ad"]) <= set(AD_KEYS):
        errors.append(f"ad group {group.get('name')!r}: its ad needs headlines, descriptions, images or videos only")
    return errors


def _change_errors(item: dict) -> list[str]:
    errors = [] if item.get("level") in ("campaign", "ad_group") else ["level must be campaign or ad_group"]
    if not str(item.get("id", "")).isdigit():
        errors.append("id is missing")
    wanted = item.get("set") or {}
    if "status" in wanted and wanted["status"] not in STATUSES:
        errors.append("status must be ENABLED or PAUSED")
    return errors


def _positive(value) -> bool:
    try:
        return float(value) > 0
    except (TypeError, ValueError):
        return False


def _live(client, account: str, waiting: list[tuple[int, dict]]) -> dict:
    """The campaigns and ad groups as they are now, by id, with names to find ones already made."""
    campaigns = {str(row.campaign.id): {"name": row.campaign.name, "status": row.campaign.status.name,
                                        "end": str(row.campaign.end_date_time or "")[:10]}
                 for row in mutations.search(client, account, "SELECT campaign.id, campaign.name, campaign.status, "
                                          "campaign.end_date_time FROM campaign WHERE campaign.status != 'REMOVED'",
                                          "the campaigns")}
    wanted = {str(item.get("campaign_id")) for _, item in waiting if item["type"] != "new_campaign"}
    wanted = sorted(key for key in wanted if key.isdigit())
    groups = {} if not wanted else {
        str(row.ad_group.id): {"name": row.ad_group.name, "status": row.ad_group.status.name,
                               "campaign_id": str(row.campaign.id)}
        for row in mutations.search(client, account, "SELECT campaign.id, ad_group.id, ad_group.name, ad_group.status "
                                 f"FROM ad_group WHERE ad_group.status != 'REMOVED' AND campaign.id IN "
                                 f"({', '.join(wanted)})", "the ad groups")}
    return {"campaign": campaigns, "ad_group": groups}


def _checked(waiting: list[tuple[int, dict]], state: dict, profile: dict) -> tuple[list, dict[int, dict]]:
    """The items to send; a receipt now for each made already or no longer possible."""
    excluded = {str(item) for item in profile.get("goals", {}).get("excluded_entities", [])}
    ready, outcomes = [], {}
    for index, item in waiting:
        found, error = _verdict(item, state, excluded)
        if found:
            outcomes[index] = _receipt(index, item, "ok", id=found, note="already in Google Ads")
        elif error:
            outcomes[index] = _receipt(index, item, "failed", error=error)
        else:
            ready.append((index, item))
    return ready, outcomes


def _verdict(item: dict, state: dict, excluded: set[str]) -> tuple[str, str]:
    """(the id when it is already done, the reason when it can't be sent)."""
    campaigns, groups = state["campaign"], state["ad_group"]
    if item["type"] == "new_campaign":
        same = [key for key, campaign in campaigns.items() if campaign["name"] == item["name"]]
        return (same[0], "") if same else ("", "")
    campaign_id = str(item.get("campaign_id"))
    if campaign_id not in campaigns:
        return "", f"campaign {campaign_id} is removed or not found"
    if campaign_id in excluded:
        return "", "its campaign is excluded by the account's rules"
    if item["type"] == "new_ad_group":
        same = [key for key, group in groups.items() if group["campaign_id"] == campaign_id and group["name"] == item["name"]]
        return (same[0], "") if same else ("", "")
    return _change_verdict(item, campaigns if item["level"] == "campaign" else groups)


def _change_verdict(item: dict, live: dict) -> tuple[str, str]:
    now = live.get(str(item["id"]))
    if now is None:
        return "", f"{item['level'].replace('_', ' ')} {item['id']} is removed or not found"
    wanted, before = item.get("set") or {}, item.get("before") or {}
    if wanted and all(str(now.get(key, "")) == str(value) for key, value in wanted.items()) \
            and not item.get("locations") and not item.get("languages") and item.get("conversion_actions") is None:
        return str(item["id"]), ""
    changed = [key for key, value in before.items() if str(now.get(key, "")) != str(value)]
    if changed:
        return "", f"its {', '.join(changed)} changed after it was proposed (now {', '.join(str(now.get(k)) for k in changed)})"
    return "", ""


def _assets(client, account: str, found: dict[str, dict]) -> tuple[dict[str, str], str]:
    if not found:
        return {}, ""
    operations, temporary = mutations.asset_operations(client, account, found, mutations.TempIds())
    try:
        return mutations.created(mutations.retrying(lambda: mutations.mutate(client, account, operations)),
                                 operations, temporary), ""
    except Exception as exc:
        return {}, f"creating the images and videos: {mutations.message(exc)}"


def _send(client, account: str, unit: list[tuple[int, dict]], names: dict[str, str]) -> dict[int, dict]:
    """One campaign's items in one request: all or nothing, sent again when Google says to try again."""
    pairs = unit_operations(client, account, unit, names, mutations.TempIds())
    at = dt.datetime.now(dt.timezone.utc).isoformat()
    try:
        response = mutations.retrying(lambda: mutations.mutate(client, account, [operation for operation, _ in pairs]))
    except Exception as exc:
        if getattr(exc, "failure", None) is None:   # no answer from Google: it may or may not be made
            return {i: _receipt(i, item, "pending", error="Google Ads gave no clear answer; check the campaign: "
                                + mutations.message(exc)) for i, item in unit}
        return _refused(client, exc, pairs, unit)
    made = _made(pairs, response)
    return {i: _receipt(i, item, "ok", id=made.get(i, str(item.get("id") or "")), executed_at=at) for i, item in unit}


def _refused(client, exc, pairs: list, unit: list[tuple[int, dict]]) -> dict[int, dict]:
    """Google refused the request, so none of it was made: each item's reason, or its neighbour's."""
    bad, unclear = mutations.rejected(client, exc)
    reasons: dict[int, list[str]] = defaultdict(list)
    for position, text in bad.items():
        reasons[pairs[position][1]].append(text)
    other = "; ".join(unclear) or "another change of this campaign was refused, so none of it was made"
    return {i: _receipt(i, item, "failed", error="; ".join(reasons.get(i) or [other])) for i, item in unit}


def _made(pairs: list, response) -> dict[int, str]:
    """The id Google gave each new campaign or ad group, by item number."""
    made = {}
    for (operation, index), result in zip(pairs, list(getattr(response, "mutate_operation_responses", []) or [])):
        for kind in ("campaign", "ad_group"):
            if getattr(operation, f"{kind}_operation").create.name and index not in made:
                name = getattr(result, f"{kind}_result").resource_name
                made[index] = str(name).rsplit("/", 1)[-1] if name else ""
    return made


def _receipt(index: int, item: dict, status: str, **more) -> dict:
    return {"change_index": index, "type": item.get("type", ""),
            "name": item.get("name") or (item.get("set") or {}).get("name") or item.get("name_now", ""),
            "campaign": item.get("campaign_name", item.get("name", "")), "status": status, **more}


def _receipts(plan: dict, waiting: list[tuple[int, dict]], outcomes: dict[int, dict]) -> list[dict]:
    receipts = {int(r["change_index"]): r for r in plan.get("apply_results") or []
                if isinstance(r, dict) and str(r.get("change_index", "")).isdigit()}
    for index, item in waiting:
        receipts[index] = outcomes.get(index) or receipts.get(index) or _receipt(index, item, "not_sent")
    return [receipts[index] for index in sorted(receipts)]


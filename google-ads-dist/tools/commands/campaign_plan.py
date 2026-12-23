"""Reading a campaign plan, as the agent writes it from whatever the person gave, into the items campaign-apply sends
(apply/campaigns.py). It finds campaigns and ad groups by id or exact name in today's pulls, takes each ad's text,
images and videos with where they came from, and checks what the apply step and the account's rules would refuse.

    {"campaigns": [{"name", "type": "installs" | "engagement", "app_id", "app_store": "google" | "apple", "goal",
                    "target_cpa" | "target_roas", "daily_budget", "locations", "languages", "conversion_actions",
                    "start", "end", "status", "ad_groups": [ad group]}],
     "ad_groups": [{"campaign": id or name, "name", "status", "ad": ad}],
     "changes":   [{"campaign": id or name, or "ad_group": id (with "campaign" when it is a name),
                    "status", "name", "end", "locations": {"add", "remove"}, "languages": {"add", "remove"},
                    "conversion_actions": [ids]}]}
    ad: {"source": given | written | made, "headlines": [text or {"text", "source"}], "descriptions": [...],
         "images": [file, link or asset id, or {"image", "source"}], "videos": [YouTube link or asset id, or
         {"video", "source"}]}

New campaigns and ad groups start PAUSED unless the plan says ENABLED.
"""

from __future__ import annotations

import datetime as dt
import re

from apply.ads import edit, rule_errors
from apply.campaigns import GOALS, item_errors
from apply.main import ApplyError

from .media import Media

SUBTYPES = {"installs": "APP_CAMPAIGN", "engagement": "APP_CAMPAIGN_FOR_ENGAGEMENT"}
STORES = {"google": "GOOGLE_APP_STORE", "android": "GOOGLE_APP_STORE", "apple": "APPLE_APP_STORE",
          "ios": "APPLE_APP_STORE"}
AD_PARTS = (("headlines", "HEADLINE", "text"), ("descriptions", "DESCRIPTION", "text"), ("images", "IMAGE", "image"),
            ("videos", "VIDEO", "video"))


class Account:
    """The account's campaigns and ad groups in today's pulls, and the account's rules."""

    def __init__(self, campaigns: list[dict], groups: list[dict], excluded: set[str]):
        self.campaigns = {str(row["campaign_id"]): row for row in campaigns}
        self.groups = {str(row["ad_group_id"]): row for row in groups}
        self.excluded = excluded

    def campaign(self, value) -> tuple[dict | None, str]:
        text = str(value or "").strip()
        found = self.campaigns.get(text) or next((row for row in self.campaigns.values()
                                                  if row["campaign_name"] == text), None)
        if found is None:
            return None, f"no campaign {text!r} in today's campaign_setup (by id or exact name)"
        if str(found["campaign_id"]) in self.excluded:
            return None, f"campaign {found['campaign_name']!r} is excluded by the account's rules"
        return found, ""

    def group_named(self, campaign_id: str, name: str) -> dict | None:
        return next((row for row in self.groups.values()
                     if str(row["campaign_id"]) == campaign_id and row["ad_group_name"] == name), None)


def items(plan: dict, known: Account, given_media: Media) -> tuple[list[dict], list[str]]:
    """The plan's items, and every problem with them."""
    if not isinstance(plan, dict) or not any(plan.get(key) for key in ("campaigns", "ad_groups", "changes")):
        return [], ["the plan has no campaigns, ad_groups or changes"]
    found, problems = [], []
    for key, read in (("campaigns", _new_campaign), ("ad_groups", _new_ad_group), ("changes", _change)):
        for number, entry in enumerate(plan.get(key) or [], 1):
            item, errors = read(entry if isinstance(entry, dict) else {}, known, given_media)
            found.append(item)
            label = f"{key} #{number} ({item.get('name') or item.get('name_now') or '?'})"
            form = [] if item["type"] == "change" and errors else item_errors(item)   # a change not found has no form
            problems += [f"{label}: {error}" for error in errors + form]
    return found, problems


def _new_campaign(entry: dict, known: Account, given_media: Media) -> tuple[dict, list[str]]:
    item = _campaign_fields(entry)
    errors = [f"there is already a campaign called {item['name']!r}"] if any(
        row["campaign_name"] == item["name"] for row in known.campaigns.values()) else []
    errors += _date_errors(item)
    if GOALS.get(item["goal"]) not in ("target_cpa", "target_roas"):
        item["target_cpa"] = item["target_roas"] = None
    item["ad_groups"] = []
    for group in entry.get("ad_groups") or []:
        read, more = _group(group if isinstance(group, dict) else {}, given_media)
        item["ad_groups"].append(read)
        errors += [f"ad group {read['name']!r}: {error}" for error in more]
    names = [group["name"] for group in item["ad_groups"]]
    return item, errors + [f"two ad groups are called {n!r}" for n in sorted({n for n in names if names.count(n) > 1})]


def _campaign_fields(entry: dict) -> dict:
    name = str(entry.get("name") or "").strip()
    kind = str(entry.get("type") or entry.get("subtype") or "installs").strip()
    store = str(entry.get("app_store") or "")
    return {"type": "new_campaign", "name": name, "campaign_name": name,
            "subtype": SUBTYPES.get(kind.lower(), kind.upper()), "app_id": str(entry.get("app_id") or "").strip(),
            "app_store": STORES.get(store.lower(), store.upper()), "goal": str(entry.get("goal") or "").strip().upper(),
            "target_cpa": entry.get("target_cpa"), "target_roas": entry.get("target_roas"),
            "daily_budget": entry.get("daily_budget"), "status": _status(entry),
            "locations": list(entry.get("locations") or []), "languages": list(entry.get("languages") or []),
            "conversion_actions": [_id(value) for value in entry.get("conversion_actions") or []],
            "start": str(entry.get("start") or ""), "end": str(entry.get("end") or "")}


def _new_ad_group(entry: dict, known: Account, given_media: Media) -> tuple[dict, list[str]]:
    campaign, error = known.campaign(entry.get("campaign"))
    item, errors = _group(entry, given_media)
    item.update(type="new_ad_group", campaign_id=str(campaign["campaign_id"]) if campaign else "",
                campaign_name=campaign["campaign_name"] if campaign else str(entry.get("campaign") or ""))
    if error:
        errors.insert(0, error)
    elif known.group_named(item["campaign_id"], item["name"]):
        errors.insert(0, f"campaign {item['campaign_name']!r} already has an ad group called {item['name']!r}")
    return item, errors


def _group(entry: dict, given_media: Media) -> tuple[dict, list[str]]:
    """An ad group with its ad: each line, image and video with where it came from, checked as Google would."""
    ad = entry.get("ad") if isinstance(entry.get("ad"), dict) else {}
    default = str(ad.get("source") or "").strip().lower()
    read, errors = {}, []
    for key, field, word in AD_PARTS:
        read[key], more = _parts(ad.get(key) or [], field, word, default, given_media)
        errors += more
    adds = [{"field": field, "action": "add", "new": entry.get("text") or entry["ref"]}
            for key, field, _ in AD_PARTS for entry in read[key]]
    return {"name": str(entry.get("name") or "").strip(), "status": _status(entry), "ad": read}, errors + edit({}, adds)[1]


def _parts(values: list, field: str, word: str, default: str, given_media: Media) -> tuple[list[dict], list[str]]:
    """One part of an ad (its headlines, say): each value as given, or as {word: value, "source": ...}."""
    kept, errors = [], []
    for value in values:
        text, source = (value.get(word), value.get("source")) if isinstance(value, dict) else (value, None)
        more, part = _part(field, str(text or ""), str(source or default).lower(), given_media)
        errors += more
        kept += [part] if part else []
    return kept, errors


def _part(field: str, value: str, source: str, given_media: Media) -> tuple[list[str], dict | None]:
    try:
        new = value if field in ("HEADLINE", "DESCRIPTION") else \
            given_media.image(value) if field == "IMAGE" else given_media.video(value)
    except ApplyError as exc:
        return [str(exc)], None
    errors = rule_errors({"field": field, "action": "add", "new": new, "source": source}, [])
    kept = {"text": new} if field in ("HEADLINE", "DESCRIPTION") else {"ref": new}
    return errors, {**kept, "source": source}


def _change(entry: dict, known: Account, given_media: Media) -> tuple[dict, list[str]]:
    wanted = {key: str(entry[key]).strip() for key in ("status", "name", "end") if entry.get(key)}
    if "status" in wanted:
        wanted["status"] = wanted["status"].upper()
    item = {"type": "change", "set": wanted, "locations": entry.get("locations") or None,
            "languages": entry.get("languages") or None,
            "conversion_actions": None if entry.get("conversion_actions") is None else
            [_id(value) for value in entry["conversion_actions"]]}
    if entry.get("ad_group"):
        return _group_change(item, entry, known)
    campaign, error = known.campaign(entry.get("campaign"))
    if error:
        return item, [error]
    item.update(level="campaign", id=str(campaign["campaign_id"]), campaign_id=str(campaign["campaign_id"]),
                campaign_name=campaign["campaign_name"], name_now=campaign["campaign_name"],
                before={"status": campaign["campaign_status"], "name": campaign["campaign_name"],
                        "end": str(campaign.get("end_date_time") or "")[:10]})
    item["before"] = {key: item["before"][key] for key in wanted}
    return item, _date_errors(wanted) + _nothing(item)


def _group_change(item: dict, entry: dict, known: Account) -> tuple[dict, list[str]]:
    value = str(entry["ad_group"]).strip()
    group = known.groups.get(value)
    if group is None and entry.get("campaign"):
        campaign, _ = known.campaign(entry["campaign"])
        group = known.group_named(str(campaign["campaign_id"]), value) if campaign else None
    if group is None:
        return item, [f"no ad group {value!r} in today's ad_group_inventory (by id, or by name with its campaign)"]
    if str(group["campaign_id"]) in known.excluded:
        return item, ["its campaign is excluded by the account's rules"]
    extra = [key for key in ("locations", "languages", "conversion_actions") if item.get(key) is not None]
    item.update(level="ad_group", id=str(group["ad_group_id"]), campaign_id=str(group["campaign_id"]),
                campaign_name=group["campaign_name"], name_now=group["ad_group_name"],
                before={key: {"status": group["ad_group_status"], "name": group["ad_group_name"]}[key]
                        for key in item["set"] if key in ("status", "name")})
    errors = [f"an ad group has no {', '.join(extra)}; change them on its campaign"] if extra else []
    errors += ["an ad group has no end date; change it on its campaign"] if "end" in item["set"] else []
    return item, errors + _nothing(item)


def _nothing(item: dict) -> list[str]:
    changes = item["set"] or item.get("locations") or item.get("languages") or item.get("conversion_actions") is not None
    return [] if changes else ["it changes nothing: give status, name, end, locations, languages or conversion_actions"]


def _status(entry: dict) -> str:
    return str(entry.get("status") or "PAUSED").strip().upper()


def _id(value) -> str:
    return re.sub(r"^.*/", "", str(value).strip())


def _date_errors(values: dict) -> list[str]:
    errors = []
    for key in ("start", "end"):
        if values.get(key):
            try:
                dt.date.fromisoformat(values[key])
            except ValueError:
                errors.append(f"{key} must be a date like 2026-12-24, not {values[key]!r}")
    return errors


def places(found: list[dict]) -> tuple[set[str], set[str]]:
    """Every location and language the items name, to look up with Google once."""
    locations, languages = set(), set()
    for item in found:
        for key, into in (("locations", locations), ("languages", languages)):
            value = item.get(key)
            values = value if isinstance(value, list) else [v for part in ("add", "remove")
                                                           for v in (value or {}).get(part) or []]
            into.update(str(v).strip() for v in values)
    return locations, languages


def resolve(found: list[dict], location_ids: dict[str, str], language_ids: dict[str, str]) -> None:
    """Put Google's ids in place of the names, keeping what was given to show."""
    for item in found:
        for key, ids in (("locations", location_ids), ("languages", language_ids)):
            value = item.get(key)
            if isinstance(value, list):
                item[f"{key}_given"], item[key] = value, [ids.get(str(v).strip(), str(v)) for v in value]
            elif isinstance(value, dict):
                item[f"{key}_given"] = value
                item[key] = {part: [ids.get(str(v).strip(), str(v)) for v in value.get(part) or []]
                             for part in ("add", "remove")}

"""`campaign-propose --plan <file or JSON>`: new app campaigns, new ad groups and changes to campaigns and ad groups
as one proposal to approve. The plan's format is in campaign_plan.py; what to create or change, and every line of
text, are the agent's and the person's.

It finds campaigns and ad groups in today's pulls (campaign_setup, ad_group_inventory), takes the images and videos
from wherever they were given (commands/media.py), looks up place and language names with Google, checks Google's
rules and the account's, then asks Google to check the whole thing without changing anything. One problem saves
nothing. The page shows the new daily spend and, for every line, image and video, where it came from."""

from __future__ import annotations

import json
from pathlib import Path

from apply.campaigns import GOALS, media_refs, unit_operations
from apply.main import ApplyError
from apply.mutations import media
from gads import account
from gads.data import LoadError, latest_all

from . import campaign_plan, dry_run
from .edits import stop_if
from .errors import die
from .handover import hand_over, table
from .media import Media

COLUMNS = {"number": "#", "what": "What", "campaign_name": "Campaign", "name": "Name", "status": "Starts",
           "details": "Details"}


def campaign_propose(args) -> None:
    plan = _plan(args.plan)
    try:
        given_media = Media(args.images)
        pulled = latest_all(_pulls(plan))
        known = campaign_plan.Account(pulled["campaign_setup"].to_dict("records"),
                                      pulled["ad_group_inventory"].to_dict("records")
                                      if "ad_group_inventory" in pulled else [],
                                      {str(item) for item in account.goals().get("excluded_entities", [])})
    except (ApplyError, LoadError) as exc:
        die(str(exc))
    found, problems = campaign_plan.items(plan, known, given_media)
    google = dry_run.client()
    problems += _places(google, found)
    stop_if(problems)
    stop_if(_google_check(google, found, given_media))
    for item in found:
        item["rationale"] = str(plan.get("rationale") or args.rationale or "")
    body = _page(found, given_media)
    hand_over("proposal", _title(found), body, files=given_media.files,
              proposal={"kind": "campaign", "customer_id": account.customer_id(), "changes": found,
                        "files": sorted(given_media.files), "image_sha256": given_media.digests})
    print(body)


def _pulls(plan: dict) -> list[str]:
    """The pulls this plan needs: the campaigns always; the ad groups only when it adds or changes one."""
    changes = plan.get("changes") if isinstance(plan, dict) else None
    groups = isinstance(plan, dict) and (plan.get("ad_groups") or any(
        isinstance(change, dict) and change.get("ad_group") for change in changes or []))
    return ["campaign_setup", *(["ad_group_inventory"] if groups else [])]


def _plan(value: str) -> dict:
    text = str(value or "").strip()
    try:
        return json.loads(text if text.startswith("{") else Path(text).expanduser().read_text())
    except (OSError, ValueError) as exc:
        die(f"the plan must be a JSON file or JSON ({exc}); its format is in campaign-propose's help")


def _places(google, found: list[dict]) -> list[str]:
    locations, languages = campaign_plan.places(found)
    try:
        location_ids, problems = dry_run.locations(google, sorted(locations))
        language_ids, more = dry_run.languages(google, sorted(languages)) if languages else ({}, [])
    except ApplyError as exc:
        return [str(exc)]
    campaign_plan.resolve(found, location_ids, language_ids)
    return problems + more


def _google_check(google, found: list[dict], given_media: Media) -> list[str]:
    numbered = list(enumerate(found, 1))
    try:
        new = media({"files": {ref: str(path) for ref, path in given_media.files.items()}},
                    set().union(*(media_refs(item) for item in found)))
    except ApplyError as exc:
        return [str(exc)]
    customer = account.customer_id()

    def build(names, ids):
        return [(operation, f"#{index} {_what(found[index - 1])} {found[index - 1].get('name') or ''}".strip())
                for operation, index in unit_operations(google, customer, numbered, names, ids)]

    return dry_run.check(google, new, build)


def _title(found: list[dict]) -> str:
    counts = _counts(found)
    return "Campaigns: " + ", ".join(f"{count} {what}" for what, count in counts.items() if count)


def _counts(found: list[dict]) -> dict[str, int]:
    return {"new campaigns": sum(item["type"] == "new_campaign" for item in found),
            "new ad groups": sum(item["type"] == "new_ad_group" for item in found)
            + sum(len(item.get("ad_groups") or []) for item in found),
            "changes": sum(item["type"] == "change" for item in found)}


def _page(found: list[dict], given_media: Media) -> str:
    currency = str(account.settings().get("currency") or "")
    budgets = [(item["name"], float(item["daily_budget"])) for item in found if item["type"] == "new_campaign"]
    lines = [_title(found) + "."]
    if budgets:
        lines.append(f"New daily budget: {sum(b for _, b in budgets):,.2f} {currency} in all ("
                     + "; ".join(f"{name} {budget:,.2f}" for name, budget in budgets) + "). Each new campaign is "
                     "declared as not political advertising aimed at the EU.")
    live = [item.get("name") for item in found if item.get("status") == "ENABLED" and item["type"] != "change"]
    lines.append(f"Turned on as soon as it goes live (it spends if its campaign is on): {', '.join(live)}." if live else
                 "Every new campaign and ad group starts paused; turning one on is a change to approve.")
    lines.append("Google checked all of it and accepts it; Bob checks the live account again before sending.")
    rows = [{"number": index, "what": _what(item), "campaign_name": item.get("campaign_name", ""),
             "name": item.get("name") or item.get("name_now", ""), "status": item.get("status", ""),
             "details": _details(item, currency)} for index, item in enumerate(found, 1)]
    return "\n\n".join([*lines, table(rows, COLUMNS), *_ads(found, given_media)])


def _what(item: dict) -> str:
    return {"new_campaign": "new campaign", "new_ad_group": "new ad group"}.get(
        item["type"], f"change to {str(item.get('level', '')).replace('_', ' ')}")


def _details(item: dict, currency: str) -> str:
    if item["type"] == "new_campaign":
        return _campaign_details(item, currency)
    if item["type"] == "new_ad_group":
        return "its ad is below"
    return _change_details(item)


def _campaign_details(item: dict, currency: str) -> str:
    how = GOALS.get(item["goal"], "")
    target = f", {how.replace('_', ' ')} {item[how]}" if how in ("target_cpa", "target_roas") else ""
    places, languages = (", ".join(map(str, item.get(f"{key}_given") or [])) or "none"
                         for key in ("locations", "languages"))
    return (f"{item['subtype']} for {item['app_id']} ({item['app_store']}); {item['goal']}{target}; "
            f"{float(item['daily_budget']):,.2f} {currency} a day; places {places}; languages {languages}; "
            f"{item['start'] or 'from now'} to {item['end'] or 'no end'}; {len(item['ad_groups'])} ad groups")


def _change_details(item: dict) -> str:
    parts = [f"{key} {item.get('before', {}).get(key, '?')} → {value}" for key, value in item["set"].items()]
    for key in ("locations", "languages"):
        for part, values in (item.get(f"{key}_given") or {}).items():
            parts += [f"{key} {part}: {', '.join(map(str, values))}"] if values else []
    if item.get("conversion_actions") is not None:
        parts.append(f"conversion goals → {', '.join(item['conversion_actions']) or 'the account default'}")
    return "; ".join(parts)


def _ads(found: list[dict], given_media: Media) -> list[str]:
    """Each new ad: its lines, images and videos, with where each came from."""
    sections = []
    for item in found:
        groups = item.get("ad_groups") or ([item] if item["type"] == "new_ad_group" else [])
        for group in groups:
            rows = [{"part": key[:-1], "value": entry.get("text") or given_media.shown(entry["ref"]),
                     "source": entry["source"]} for key in ("headlines", "descriptions", "images", "videos")
                    for entry in group["ad"].get(key) or []]
            sections.append(f"**{item.get('campaign_name')} / {group['name']}**\n\n"
                            + table(rows, {"part": "Part", "value": "Text or media", "source": "From"}))
    return sections

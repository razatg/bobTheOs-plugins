"""`ads-propose`: edits to app ads (headlines, descriptions, images, videos) as one proposal to approve.

Each row adds, replaces or takes out one thing in one ad: ad_id, field (HEADLINE, DESCRIPTION, IMAGE or VIDEO), old,
new, source (given, written or made: who gave or made the new text or media) and an optional rationale. Old empty
adds new, new empty takes old out, both replace. Which ads and what goes in them are the agent's and the person's.
New images come from --images (a creative, an image set or image files), an https link or an asset id; videos from
a YouTube link or an asset id. With a creative and no --changes, each of its images replaces what it was made from,
in every ad that has that today.

This reads each ad from today's pulls of only what the edits touch, checks the edits with the apply step's own rules (apply/ads.py) and the
account's, then asks Google to check the whole thing without changing anything. One problem saves nothing."""

from __future__ import annotations

from apply.ads import ACTIONS, FIELDS, ad_operation, changed_parts, edit, new_media, rule_errors
from apply.main import ApplyError
from apply.mutations import media
from gads import account
from gads.data import LoadError, latest_all

from . import dry_run
from .edits import checked, stop_if
from .errors import die
from .given import given
from .handover import hand_over, table
from .media import Media

INVENTORIES = {"creative_text_inventory": None, "creative_image_inventory": "IMAGE",
               "creative_video_inventory": "VIDEO"}
NEEDS = {"HEADLINE": "creative_text_inventory", "DESCRIPTION": "creative_text_inventory",
         "IMAGE": "creative_image_inventory", "VIDEO": "creative_video_inventory"}
WANTED = ("each edit needs ad_id, field (HEADLINE, DESCRIPTION, IMAGE or VIDEO), old and new: old empty adds new, new "
          "empty takes old out, both replace; source (given, written or made) for anything new; rationale optional")
COLUMNS = {"campaign_name": "Campaign", "ad_group_name": "Ad group", "ad_id": "Ad", "field": "Field",
           "action": "Edit", "old": "Now", "shown": "New", "source": "From", "rationale": "Why"}
SHOWN = 40


def ads_propose(args) -> None:
    try:
        given_media = Media(args.images)
    except ApplyError as exc:
        die(str(exc))
    if args.changes:
        rows = given(args.changes, WANTED)
        ads = _ads({str(row.get("field") or "").strip().upper() for row in rows})
    else:
        ads = _ads({"IMAGE"})
        rows = _from_creative(given_media, ads)
    goals = account.profile().get("goals", {})
    protected = [str(name) for name in goals.get("protected_names", [])]
    edits = [_change(row, args.rationale, given_media, protected) for row in rows]
    changes, problems = checked(edits, ads, {str(item) for item in goals.get("excluded_entities", [])},
                                "creative inventories")
    afters, more = _after(changes, ads)
    stop_if(problems + more)
    stop_if(_google_check(afters, given_media))
    lines = _summary(changes)
    shown = [dict(change, shown=given_media.shown(change["new"]) if change["field"] in ("IMAGE", "VIDEO")
                  else change["new"]) for change in changes]
    hand_over("proposal", f"Ads: {len(changes)} edits", "\n\n".join([*lines, table(shown, COLUMNS)]),
              files=given_media.files,
              proposal={"kind": "ads", "customer_id": account.customer_id(), "changes": changes,
                        "files": sorted(given_media.files), "image_sha256": given_media.digests})
    more_rows = [f"and {len(changes) - SHOWN} more in the saved proposal"] if len(changes) > SHOWN else []
    print("\n\n".join([*lines, table(shown[:SHOWN], COLUMNS), *more_rows]))


def _ads(fields: set[str]) -> dict[str, dict]:
    """Each ad in today's pulls of what the edits touch (a text edit needs no image or video pull): where it is,
    and its parts of those kinds."""
    wanted = sorted({NEEDS[field] for field in fields if field in NEEDS} or {"creative_text_inventory"})
    try:
        pulled = latest_all(wanted)
    except LoadError as exc:
        die(str(exc))
    ads: dict[str, dict] = {}
    for inventory, frame in pulled.items():
        field = INVENTORIES[inventory]
        for row in frame.to_dict("records"):
            ad = ads.setdefault(str(row["ad_id"]), {
                "campaign_id": str(row["campaign_id"]), "campaign_name": row["campaign_name"],
                "ad_group_id": str(row["ad_group_id"]), "ad_group_name": row["ad_group_name"],
                "enabled": row.get("ad_status", "ENABLED") == "ENABLED", **{key: [] for key in FIELDS}})
            key, value = (str(row["field_type"]), str(row["asset_text"])) if field is None else \
                (field, str(row["asset_id"]))
            if key in ad and value not in ad[key]:
                ad[key].append(value)
    return ads


def _from_creative(given_media: Media, ads: dict[str, dict]) -> list[dict]:
    """Each image of a creative in place of the images it was made from, in every ad that has them today."""
    if not given_media.derived:
        die(f"give the edits with --changes, or a creative made from the ads' images with --images; {WANTED}")
    rows = [{"ad_id": ad_id, "field": "IMAGE", "old": old, "new": made["file"], "source": "made"}
            for made in given_media.derived for old in made["derived_from"]
            for ad_id, ad in ads.items() if old in ad["IMAGE"]]
    if not rows:
        die("no image of the creative was made from an image in a live ad today; say where each goes with --changes")
    return rows


def _change(row: dict, rationale: str, given_media: Media, protected: list[str]) -> tuple[dict, list[str]]:
    change = _row(row, rationale)
    if not change["action"]:
        return change, ["old and new are both empty"]
    if change["new"] and change["field"] in ("IMAGE", "VIDEO"):
        try:
            change["new"] = given_media.image(change["new"]) if change["field"] == "IMAGE" else \
                given_media.video(change["new"])
        except ApplyError as exc:
            return change, [str(exc)]
    return change, rule_errors(change, protected)


def _row(row: dict, rationale: str) -> dict:
    """A row as a change: old empty adds, new empty takes out, both replace."""
    field = str(row.get("field") or "").strip().upper()
    old, new = (str(row.get(key) or "") for key in ("old", "new"))
    if field in ("IMAGE", "VIDEO"):
        old, new = old.strip(), new.strip()
    return {"ad_id": str(row.get("ad_id") or "").replace("-", "").strip(), "field": field,
            "action": "replace" if old and new else "add" if new else "remove" if old else "",
            "old": old, "new": new, "source": str(row.get("source") or "").strip().lower(),
            "rationale": str(row.get("rationale") or rationale or "")}


def _after(changes: list[dict], ads: dict[str, dict]) -> tuple[dict[str, dict], list[str]]:
    """Each ad after all its edits, checked as one."""
    afters, problems = {}, []
    for ad_id in sorted({change["ad_id"] for change in changes if change["ad_id"] in ads}):
        mine = [change for change in changes if change["ad_id"] == ad_id and change["field"] in FIELDS
                and change["action"] in ACTIONS]
        after, errors = edit(ads[ad_id], mine)
        afters[ad_id] = changed_parts(after, mine)
        problems += [f"ad {ad_id}: {error}" for error in errors]
    return afters, problems


def _google_check(afters: dict[str, dict], given_media: Media) -> list[str]:
    google = dry_run.client()
    try:
        found = media({"files": {ref: str(path) for ref, path in given_media.files.items()}},
                      set().union(*(new_media(after) for after in afters.values())))
    except ApplyError as exc:
        return [str(exc)]
    customer = account.customer_id()
    return dry_run.check(google, found, lambda names, ids: [
        (ad_operation(google, customer, ad_id, after, names), f"ad {ad_id}") for ad_id, after in afters.items()])


def _summary(changes: list[dict]) -> list[str]:
    counts = {field: sum(change["field"] == field for change in changes) for field in FIELDS}
    what = ", ".join(f"{count} {field.lower()}" for field, count in counts.items() if count)
    sources = {source: sum(change.get("source") == source for change in changes) for source in ("given", "written", "made")}
    given_by = ", ".join(f"{count} {source}" for source, count in sources.items() if count)
    count = len({change["ad_id"] for change in changes})
    return [f"{len(changes)} edits to {count} {'ad' if count == 1 else 'ads'} ({what}).",
            *([f"New text and media: {given_by} (given: by the person; written: by the agent; made: by a plugin from "
               "what the person gave)."] if given_by else []),
            "Google checked these edits and accepts them; Bob checks the live ads again before sending."]

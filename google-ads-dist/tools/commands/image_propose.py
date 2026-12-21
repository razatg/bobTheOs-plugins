"""`ad-images-propose`: image edits as a proposal to approve. Each row adds, replaces or takes out one image of one
ad; which ones are the agent's and the person's. New images come from a creative file (Bob's handover format, made
by a plugin such as Creative Studio), which brings its images with it. Without --changes, each ready image of the
creative replaces the images it was made from (its `derived_from`), in every ad that has them today.

It fills in each ad's campaign and ad group from today's creative_image_inventory pull and checks the edits with the
apply step's own rules (apply/ad_images.py). One failing edit saves nothing. It changes nothing in Google Ads."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from apply.ad_images import ACTIONS, edit, image_info, rule_errors
from apply.main import ApplyError
from gads import account
from gads.data import LoadError, latest

from .errors import die
from .edits import checked, stop_if, summary
from .given import given
from .handover import hand_over, table

INVENTORY = "creative_image_inventory"
WANTED = ("each edit needs ad_id, old_asset_id and new_image (a file of the creative, as it names it): old_asset_id "
          "empty adds new_image, new_image empty takes the old image out, both replace; rationale is optional")
COLUMNS = {"campaign_name": "Campaign", "ad_group_name": "Ad group", "ad_id": "Ad", "action": "Edit",
           "old_asset_id": "Image now", "picture": "New image", "size": "Size", "rationale": "Why"}
SHOWN = 40


def ad_images_propose(args) -> None:
    try:
        ads = _ads(latest(INVENTORY).to_dict("records"))
    except LoadError as exc:
        die(str(exc))
    creative, outputs = _creative(args.images) if args.images else (None, {})
    rows = given(args.changes, WANTED) if args.changes else _from_creative(creative, outputs, ads)
    excluded = {str(item) for item in account.profile().get("goals", {}).get("excluded_entities", [])}
    files: dict[str, Path] = {}
    edits = []
    for row in rows:
        change, errors = _change(row, args.rationale, outputs, files)
        edits.append((change, errors or rule_errors(change)))
    changes, problems = checked(edits, ads, excluded, INVENTORY)
    stop_if(problems + _after(changes, ads))
    lines = summary(changes, "image")
    shown = [dict(change, picture=f"![{Path(change['new_image']).name}]({change['new_image']})"
                  if change.get("new_image") else "") for change in changes]
    hand_over("proposal", f"Ad images: {len(changes)} edits", "\n\n".join([*lines, table(shown, COLUMNS)]),
              files=files, proposal={"kind": "ad-images", "customer_id": account.customer_id(), "changes": changes,
                                     "files": sorted(files)})
    more = [f"and {len(changes) - SHOWN} more in the saved proposal"] if len(changes) > SHOWN else []
    print("\n\n".join([*lines, table(shown[:SHOWN], COLUMNS), *more]))


def _ads(rows: list[dict]) -> dict[str, dict]:
    """Each ad in today's pull: where it is and its image asset ids."""
    ads: dict[str, dict] = {}
    for row in rows:
        ad = ads.setdefault(str(row["ad_id"]), {
            "campaign_id": str(row["campaign_id"]), "campaign_name": row["campaign_name"],
            "ad_group_id": str(row["ad_group_id"]), "ad_group_name": row["ad_group_name"],
            "enabled": row.get("ad_status", "ENABLED") == "ENABLED", "images": []})
        if str(row["asset_id"]) not in ad["images"]:
            ad["images"].append(str(row["asset_id"]))
    return ads


def _creative(value: str) -> tuple[dict, dict[str, Path]]:
    """The creative and its ready images, by the name it gives each."""
    path = Path(value).expanduser()
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        die(f"could not read the creative {value}: {exc}")
    if not isinstance(doc, dict) or doc.get("type") != "creative":
        die(f"{value} is not a creative file (Bob's handover format, made by a plugin such as Creative Studio)")
    outputs = {}
    for output in doc.get("outputs") or []:
        if output.get("status") == "ready" and output.get("media", "image") == "image":
            outputs[str(output["file"])] = (path.parent / str(output["file"])).resolve()
    if not outputs:
        die("the creative has no ready image")
    return doc, outputs


def _from_creative(creative: dict | None, outputs: dict[str, Path], ads: dict[str, dict]) -> list[dict]:
    """Each ready image in place of the images it was made from, in every ad that has them today."""
    if creative is None:
        die(f"give the edits with --changes, or a creative with --images; {WANTED}")
    rows = []
    for output in creative.get("outputs") or []:
        if str(output.get("file")) not in outputs:
            continue
        for old in output.get("derived_from") or []:
            rows += [{"ad_id": ad_id, "old_asset_id": str(old), "new_image": str(output["file"])}
                     for ad_id, ad in ads.items() if str(old) in ad["images"]]
    if not rows:
        die("no image of the creative was made from an image in a live ad today; say where each goes with --changes")
    return rows


def _change(row: dict, rationale: str, outputs: dict[str, Path], files: dict[str, Path]) -> tuple[dict, list[str]]:
    old, new = (str(row.get(key) or "").strip() for key in ("old_asset_id", "new_image"))
    action = "replace" if old and new else "add" if new else "remove" if old else ""
    change = {"ad_id": str(row.get("ad_id") or "").replace("-", "").strip(), "action": action, "old_asset_id": old,
              "new_image": "", "rationale": str(row.get("rationale") or rationale or "")}
    if not new:
        return change, [] if action else ["old_asset_id and new_image are both empty"]
    found, errors = _new_image(new, outputs, files)
    return {**change, **found}, errors


def _new_image(new: str, outputs: dict[str, Path], files: dict[str, Path]) -> tuple[dict, list[str]]:
    """The image file of the creative a row names, as the proposal will list it."""
    source = outputs.get(new) or next((path for name, path in outputs.items() if Path(name).name == new), None)
    if source is None or not source.is_file():
        return {}, [f"{new} is not a ready image of the creative given with --images"]
    data = source.read_bytes()
    try:
        info = image_info(data, new)
    except ApplyError as exc:
        return {}, [str(exc)]
    name = f"images/{source.name}"
    if files.setdefault(name, source) != source:
        return {}, [f"two images are both called {source.name}"]
    return {"new_image": name, "image_sha256": hashlib.sha256(data).hexdigest(),
            "size": f"{info['width']}x{info['height']}"}, []


def _after(changes: list[dict], ads: dict[str, dict]) -> list[str]:
    """Each ad's images after all its edits, checked as one."""
    problems = []
    for ad_id in sorted({change["ad_id"] for change in changes if change["ad_id"] in ads}):
        mine = [change for change in changes if change["ad_id"] == ad_id and change["action"] in ACTIONS]
        _, errors = edit(ads[ad_id]["images"], mine)
        problems += [f"ad {ad_id}: {error}" for error in errors]
    return problems

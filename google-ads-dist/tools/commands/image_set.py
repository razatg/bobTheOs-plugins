"""`image-set --assets <ids>`: download chosen image assets from Google and write them as an image set (Bob's handover
format, kernel.handoff), for a plugin that makes images, such as Creative Studio. Each image's id is its asset id,
so a creative made from the set names what it was made from and ad-images-propose can put it in their place.
Which images is the agent's choice, usually from a script."""

from __future__ import annotations

import datetime as dt
import json
import os
import urllib.request
from pathlib import Path

from gads import account
from gads.data import LoadError, latest

from .errors import die

INVENTORY = "creative_image_inventory"
EXTENSIONS = {"IMAGE_PNG": ".png", "IMAGE_JPEG": ".jpg", "IMAGE_GIF": ".gif"}


def image_set(args) -> None:
    wanted = [item.strip() for item in str(args.assets).replace(" ", ",").split(",") if item.strip()]
    if not wanted:
        die("name the image assets with --assets, as asset ids separated by commas")
    try:
        rows = latest(INVENTORY).to_dict("records")
    except LoadError as exc:
        die(str(exc))
    found = {str(row["asset_id"]): row for row in rows}
    unknown = [asset for asset in wanted if asset not in found]
    if unknown:
        die(f"not image assets of a live ad in today's {INVENTORY}: {', '.join(unknown)}")
    folder = Path("image-sets") / dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    (folder / "images").mkdir(parents=True)
    images = [_download(found[asset], folder, rows) for asset in dict.fromkeys(wanted)]
    doc = {"type": "image-set", "version": 1, "title": f"{len(images)} ad images of {account.name()}",
           "notes": "Each id is a Google Ads image asset id; keep it in derived_from so the new image can take its "
                    "place in the ads.",
           "source": {"plugin": "google-ads-dist", "resource": os.environ.get("BOB_RESOURCE_KEY", ""), "ref": ""},
           "images": images}
    path = folder / "image-set.json"
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    print(f"{len(images)} images downloaded. Image set: {path.resolve()}")
    print("A plugin that makes images (Creative Studio's create-image --image-set <it>) works from it; then "
          "ad-images-propose --images <the creative it made>.")


def _download(row: dict, folder: Path, rows: list[dict]) -> dict:
    asset = str(row["asset_id"])
    url = str(row.get("image_url") or "")
    if not url.startswith("https://"):
        die(f"Google gave no image address for asset {asset}")
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            data = response.read()
    except OSError as exc:
        die(f"could not download asset {asset} from Google: {exc}")
    name = f"images/{asset}{EXTENSIONS.get(str(row.get('mime_type')), '.png')}"
    (folder / name).write_bytes(data)
    where = sorted({f"{item['campaign_name']} / {item['ad_group_name']}" for item in rows
                    if str(item["asset_id"]) == asset})
    ads = sorted({str(item["ad_id"]) for item in rows if str(item["asset_id"]) == asset})
    return {"id": asset, "file": name, "width": int(float(row.get("image_width") or 0)),
            "height": int(float(row.get("image_height") or 0)), "label": "",
            "notes": f"in {len(ads)} ads: {'; '.join(where)}"}

"""Images and videos for ads, from wherever the person gave them: files handed to the run (a creative or image set
from a plugin such as Creative Studio, or single images attached to the chat), image links, YouTube links, or assets
the account has. Each becomes a ref the apply step reads: images/<name> (a file the proposal lists), youtube:<id> or
asset:<id>."""

from __future__ import annotations

import hashlib
import json
import tempfile
import urllib.request
from pathlib import Path

from apply.main import ApplyError
from apply.mutations import image_info, youtube_id

IMAGE_TYPES = (".png", ".jpg", ".jpeg")


class Media:
    """The files given with --images, and every image a proposal uses."""

    def __init__(self, given: list[str] | None):
        self.available: dict[str, Path] = {}
        self.derived: list[dict] = []      # a creative's images with what they were made from
        self.files: dict[str, Path] = {}    # images/<name> -> file, for the proposal
        self.digests: dict[str, str] = {}
        self.info: dict[str, dict] = {}
        self._downloads = Path(tempfile.mkdtemp(prefix="google-ads-dist-images-"))
        for value in given or []:
            self._add(Path(value).expanduser())

    def _add(self, path: Path) -> None:
        if path.suffix.lower() in IMAGE_TYPES:
            self.available[path.name] = path.resolve()
            return
        try:
            doc = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            raise ApplyError(f"could not read {path.name}: {exc}") from None
        kind = doc.get("type") if isinstance(doc, dict) else None
        if kind not in ("creative", "image-set"):
            raise ApplyError(f"{path.name} is not an image, a creative or an image set")
        listed = [(item, item.get("derived_from")) for item in doc.get("outputs") or []
                  if item.get("status") == "ready" and item.get("media", "image") == "image"] if kind == "creative" \
            else [(item, None) for item in doc.get("images") or []]
        for item, derived_from in listed:
            self._listed(path.parent / str(item["file"]), str(item["file"]), derived_from)

    def _listed(self, path: Path, written: str, derived_from) -> None:
        self.available[written] = self.available[path.name] = path.resolve()
        if derived_from:
            self.derived.append({"file": written, "derived_from": [str(item) for item in derived_from]})

    def image(self, value: str) -> str:
        """The ref of an image named by the person or the agent; ApplyError when it can't be used."""
        text = str(value or "").strip()
        if text.isdigit() or text.startswith("asset:"):
            asset = text.split(":", 1)[-1]
            if not asset.isdigit():
                raise ApplyError(f"{text} is not an asset id")
            return f"asset:{asset}"
        source = self._download(text) if text.startswith("https://") else self.available.get(text)
        if source is None:
            source = next((path for name, path in self.available.items() if Path(name).name == Path(text).name), None)
        if source is None or not source.is_file():
            raise ApplyError(f"no image {text!r}: give it as a file with --images, an https link or asset:<id>")
        data = source.read_bytes()
        ref = f"images/{source.name}"
        if self.files.setdefault(ref, source) != source:
            raise ApplyError(f"two different images are both called {source.name}")
        self.info[ref] = image_info(data, source.name)
        self.digests[ref] = hashlib.sha256(data).hexdigest()
        return ref

    def _download(self, url: str) -> Path:
        name = Path(url.split("?", 1)[0]).name or "image"
        target = self._downloads / f"{hashlib.sha256(url.encode()).hexdigest()[:8]}-{name}"
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                target.write_bytes(response.read())
        except OSError as exc:
            raise ApplyError(f"could not download {url}: {exc}") from None
        return target

    @staticmethod
    def video(value: str) -> str:
        text = str(value or "").strip()
        if text.isdigit() or text.startswith("asset:"):
            return f"asset:{text.split(':', 1)[-1]}"
        found = youtube_id(text)
        if not found:
            raise ApplyError(f"{text!r} is not a YouTube link, a YouTube video id or asset:<id>")
        return f"youtube:{found}"

    def shown(self, ref: str) -> str:
        """How the proposal page shows a ref: the picture itself for a new image."""
        if ref in self.files:
            info = self.info[ref]
            return f"![{Path(ref).name}]({ref}) {info['width']}x{info['height']} {info['shape']}"
        if ref.startswith("youtube:"):
            return f"https://youtu.be/{ref[8:]}"
        return ref

"""Where things are: the advertiser this run is for, and its data folder."""

from __future__ import annotations

import datetime as dt
import os
import re
from pathlib import Path


class NoAdvertiser(Exception):
    """The run names no advertiser."""


def advertiser() -> str:
    found = os.environ.get("BOB_RESOURCE_ID", "").strip()
    if not re.fullmatch(r"\d+", found):
        raise NoAdvertiser("no DV360 advertiser for this run: the Admin adds it by its advertiser ID")
    return found


def data_dir() -> Path:
    return (Path(os.environ.get("BOB_DATA_DIR") or Path.home() / ".dv-360") / advertiser()).resolve()


def pulls_dir() -> Path:
    """Every pull: pulls/<dataset>/<advertiser>_<start>_<end>_<pulled at>.csv"""
    return data_dir() / "pulls"


def results_dir() -> Path:
    return data_dir() / "script-results"


def today() -> dt.date:
    """The date Bob treats as today (BOB_TODAY pins it in checks and tests)."""
    pinned = os.environ.get("BOB_TODAY", "")
    return dt.date.fromisoformat(pinned) if pinned else dt.date.today()


def now() -> dt.datetime:
    return dt.datetime.combine(today(), dt.datetime.now().time().replace(microsecond=0))

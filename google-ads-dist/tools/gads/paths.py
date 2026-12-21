"""Where things are: the plugin's queries, and the account's data folder Bob gives every run (BOB_DATA_DIR)."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

QUERIES = Path(__file__).resolve().parent / "queries"


def data_dir() -> Path:
    return Path(os.environ.get("BOB_DATA_DIR") or Path.cwd()).expanduser().resolve()


def raw_dir() -> Path:
    """Every pull, as Google Ads returned it: raw/<query>/<account>_<start>_<end>_<pulled at>.csv"""
    return data_dir() / "raw"


def results_dir() -> Path:
    return data_dir() / "script-results"


def today() -> dt.date:
    """The date Bob treats as today (BOB_TODAY pins it in checks and tests)."""
    pinned = os.environ.get("BOB_TODAY", "")
    return dt.date.fromisoformat(pinned) if pinned else dt.date.today()

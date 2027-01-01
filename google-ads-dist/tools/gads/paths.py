"""Where things are: the plugin's queries, and the account's data folder Bob gives every run (BOB_DATA_DIR)."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

QUERIES = Path(__file__).resolve().parent / "queries"
QUERY_FILE = "query.sql"   # in raw/<name>/: the account's own query for that dataset (fetch --gaql)


def data_dir() -> Path:
    return Path(os.environ.get("BOB_DATA_DIR") or Path.cwd()).expanduser().resolve()


def raw_dir() -> Path:
    """Every pull, as Google Ads returned it: raw/<query>/<account>_<start>_<end>_<pulled at>.csv"""
    return data_dir() / "raw"


def query_file(name: str) -> Path:
    """The query behind a dataset: one of the plugin's, or one the agent wrote for this account."""
    own = QUERIES / f"{name}.sql"
    return own if own.exists() else raw_dir() / name / QUERY_FILE


def results_dir() -> Path:
    return data_dir() / "script-results"


def today() -> dt.date:
    """The date Bob treats as today (BOB_TODAY pins it in checks and tests)."""
    pinned = os.environ.get("BOB_TODAY", "")
    return dt.date.fromisoformat(pinned) if pinned else dt.date.today()


CHANGED = "changed_at"   # in raw/: when a change last went live; pulls of the account as it is now before it are stale


def changed_at() -> dt.datetime | None:
    """When an apply last changed the account, if one has (written by apply.main, local time like pull times)."""
    from . import guard

    with guard.allowed():
        path = raw_dir() / CHANGED
        try:
            return dt.datetime.fromisoformat(path.read_text().strip())
        except (OSError, ValueError):
            return None

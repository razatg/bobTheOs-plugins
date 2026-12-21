"""A made-up account with pulls in its data folder, for the tests."""

import csv
import json
import os
import tempfile
import unittest
from pathlib import Path

ACCOUNT = "1234567890"
TODAY = "2026-12-16"   # a Wednesday: last week is 2026-12-07..2026-12-13


class Account(unittest.TestCase):
    """Each test: its own data folder, this account and its settings, today pinned."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name) / "data"
        self.data.mkdir()
        env = {"BOB_DATA_DIR": str(self.data), "BOB_RESOURCE_ID": ACCOUNT, "BOB_RESOURCE_NAME": "Made-up account",
               "BOB_SETTINGS": json.dumps({"primary_goal": "installs", "currency": "INR"}), "BOB_TODAY": TODAY,
               "BOB_GOALS": "{}"}
        saved = {key: os.environ.get(key) for key in env}
        os.environ.update(env)
        self.addCleanup(lambda: [os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value)
                                 for key, value in saved.items()])

    def pull(self, query, start, end, rows, run="20261215T090000"):
        folder = self.data / "raw" / query
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{ACCOUNT}_{start}_{end}_{run}.csv"
        with path.open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        return path

    def campaign_days(self, start_day, count, cost=100.0, installs=4, campaigns=("Brand", "Generic"), month="2026-12"):
        return [{"customer_id": ACCOUNT, "campaign_id": str(index + 1), "campaign_name": name,
                 "date": f"{month}-{day:02d}", "impressions": 1000, "clicks": 50, "cost": cost, "installs": installs,
                 "in_app_conversions": 1}
                for day in range(start_day, start_day + count) for index, name in enumerate(campaigns)]

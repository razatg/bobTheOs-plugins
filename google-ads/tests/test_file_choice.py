"""Which pulled or processed file a command reads is decided by the period in its name, never by what else the
folder holds: a stale per-type creative file never hides the general one, and bid/budget recommendations never
use bids, budgets or change history older than the trend's current week."""

import contextlib
import datetime as dt
import io
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from google_ads.tools.platform import core, data

ACCOUNT = "1234567890"


class FileChoiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for name, value in (("PROCESSED_DIR", root / "processed"), ("RAW_DIR", root / "raw")):
            patcher = patch.object(core, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.creative = core.account_processed_dir(ACCOUNT, "creative")
        self.creative.mkdir(parents=True)

    def write(self, folder: Path, name: str, age_days: float = 0) -> Path:
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n")
        stamp = time.time() - age_days * 86400
        os.utime(path, (stamp, stamp))
        return path

    def chosen(self) -> list[str]:
        return [path.name for path in data._creative_processed_paths(ACCOUNT)]

    def test_a_stale_image_file_never_hides_the_newer_general_file(self):
        # The case that hid every text asset: an image-only file from 9–23 Nov beside a newer general file.
        self.write(self.creative, f"{ACCOUNT}_2026-11-09_2026-11-23_creative_image_period.csv", age_days=20)
        self.write(self.creative, f"{ACCOUNT}_2026-12-01_2026-12-12.csv")
        self.assertEqual(self.chosen(), [f"{ACCOUNT}_2026-12-01_2026-12-12.csv"])

    def test_a_per_type_file_as_new_as_the_general_one_is_read_with_it(self):
        self.write(self.creative, f"{ACCOUNT}_2026-12-01_2026-12-12.csv")
        self.write(self.creative, f"{ACCOUNT}_2026-12-01_2026-12-12_creative_image_period.csv")
        self.write(self.creative, f"{ACCOUNT}_2026-11-01_2026-11-30_creative_headline_period.csv")   # older: left out
        self.assertEqual(self.chosen(), [f"{ACCOUNT}_2026-12-01_2026-12-12.csv",
                                         f"{ACCOUNT}_2026-12-01_2026-12-12_creative_image_period.csv"])

    def test_without_a_general_file_the_per_type_files_are_read(self):
        self.write(self.creative, f"{ACCOUNT}_2026-12-01_2026-12-12_creative_image_period.csv")
        self.write(self.creative, f"{ACCOUNT}_2026-11-01_2026-11-30_creative_image_period.csv")
        self.assertEqual(self.chosen(), [f"{ACCOUNT}_2026-12-01_2026-12-12_creative_image_period.csv"])

    def test_newest_means_the_latest_period_not_the_latest_start_or_write(self):
        self.write(self.creative, f"{ACCOUNT}_2026-11-23_2026-11-29.csv")
        self.write(self.creative, f"{ACCOUNT}_2026-11-01_2026-11-30.csv", age_days=5)       # written earlier
        self.assertEqual(data.newest_processed("creative", ACCOUNT).name, f"{ACCOUNT}_2026-11-01_2026-11-30.csv")

    def test_bid_budget_inputs_and_change_history_must_reach_the_current_week(self):
        folder = core.RAW_DIR / "bid_budget_inputs"
        self.write(folder, f"{ACCOUNT}_2026-11-01_2026-11-25_20261127T081639.csv")
        said = io.StringIO()
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(said):
            core.raw_for_customer_through("bid_budget_inputs", ACCOUNT, dt.date(2026, 12, 7))
        self.assertIn("must reach 2026-12-07 (the newest ends 2026-11-25)", said.getvalue())
        self.write(folder, f"{ACCOUNT}_2026-11-08_2026-12-07_20261208T090000.csv", age_days=1)
        self.assertEqual(core.raw_for_customer_through("bid_budget_inputs", ACCOUNT, dt.date(2026, 12, 7)).name,
                         f"{ACCOUNT}_2026-11-08_2026-12-07_20261208T090000.csv")
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            core.raw_for_customer_through("change_history", ACCOUNT, dt.date(2026, 12, 7))   # none at all


if __name__ == "__main__":
    unittest.main()

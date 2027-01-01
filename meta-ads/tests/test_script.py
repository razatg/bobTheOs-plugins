"""The script command shows a table only when its measures add up to a saved report's total, its ratios are
worked out from totals, and reach is as Meta gave it. change-propose takes a script's saved table."""

import contextlib
import csv
import io
import os
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from changes import given
from meta.run import main, script_path

ADSETS = [
    {"id": "1", "name": "Set A", "campaign_id": "11", "campaign_name": "Brand", "amount_spent": "100",
     "impressions": "10000", "clicks": "200", "mobile_app_install": "10", "reach": "8000", "cpm": "10",
     "cost_per_install": "10"},
    {"id": "2", "name": "Set B", "campaign_id": "11", "campaign_name": "Brand", "amount_spent": "300",
     "impressions": "20000", "clicks": "100", "mobile_app_install": "30", "reach": "15000", "cpm": "15",
     "cost_per_install": "10"},
    {"id": "3", "name": "Set C", "campaign_id": "12", "campaign_name": "Generic", "amount_spent": "50",
     "impressions": "5000", "clicks": "50", "mobile_app_install": "NA", "reach": "4000", "cpm": "10",
     "cost_per_install": "NA"},
]
FILE = "meta-report-adset-total-2026-12-07_2026-12-13.csv"


class Scripts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        env = mock.patch.dict(os.environ, {"BOB_OUTPUT_DIR": str(self.folder), "BOB_DATA_DIR": str(self.folder)})
        env.start()
        self.addCleanup(env.stop)
        with (self.folder / FILE).open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(ADSETS[0]))
            writer.writeheader()
            writer.writerows(ADSETS)

    def script(self, body):
        path = self.folder / "question.py"
        path.write_text("from meta import *\n" + textwrap.dedent(body))
        return self.run_file(str(path))

    def run_file(self, file):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(file)
        return code, out.getvalue() + err.getvalue()

    def test_a_breakdown_from_totals_is_shown_with_what_was_checked(self):
        code, text = self.script(f"""
            output(totals(load("{FILE}"), by="campaign_name"), "By campaign")
        """)
        self.assertEqual(code, 0, text)
        self.assertIn("| Brand | 400 | 30,000 | 300 | 40 |", text)
        self.assertIn(f"amount_spent = amount_spent of {FILE}", text)
        self.assertIn("cost_per_install recomputed", text)

    def test_rows_counted_twice_an_averaged_ratio_and_added_reach_are_refused(self):
        cases = {
            "twice": ("import pandas as pd\nrows = load(F)\noutput(pd.concat([rows, rows]), 'Twice')", "counted twice"),
            "averaged": ("rows = load(F)\nt = totals(rows, by='campaign_name')\n"
                         "t['cpm'] = rows.groupby('campaign_name')['cpm'].mean().values\noutput(t, 'Avg')",
                         "doesn't match its row's totals"),
            "reach": ("rows = load(F)\noutput(rows.groupby('campaign_name', as_index=False)[['reach']].sum(), 'Reach')",
                      "counts people"),
        }
        for name, (body, said) in cases.items():
            with self.subTest(name):
                code, text = self.script(f"F = {FILE!r}\n{body}\n")
                self.assertEqual(code, 1)
                self.assertIn(said, text)

    def test_a_part_must_say_so_and_reach_as_given_passes(self):
        code, text = self.script(f"""
            rows = load("{FILE}")
            output(rows[rows["campaign_name"] == "Brand"][["name", "amount_spent", "reach"]], "Brand", part=True)
        """)
        self.assertEqual(code, 0, text)
        self.assertIn("reach as Meta gave it", text)

    def test_a_report_not_saved_says_what_to_run_and_the_example_runs_by_name(self):
        code, text = self.script('load("meta-report-ad-total-2026-11-01_2026-11-07.csv")')
        self.assertEqual(code, 1)
        self.assertIn("run `report`", text)
        self.assertEqual(script_path("by_campaign.py").name, "by_campaign.py")
        code, text = self.run_file("by_campaign.py")
        self.assertEqual(code, 0, text)
        self.assertIn("By campaign, 2026-12-07 to 2026-12-13", text)

    def test_a_saved_table_is_a_changes_file(self):
        table = self.folder / "changes.csv"
        with table.open("w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["campaign_name", "tool", "args", "rationale", "amount_spent"])
            writer.writerow(["Brand", "ads_update_entity", '{"entity_id": "2", "daily_budget": 5000}', "cheaper", 300])
        self.assertEqual(given(str(table)), [{"tool": "ads_update_entity", "rationale": "cheaper",
                                              "args": {"entity_id": "2", "daily_budget": 5000}}])


if __name__ == "__main__":
    unittest.main()

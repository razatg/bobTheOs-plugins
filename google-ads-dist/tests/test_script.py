"""The script command shows a table only when its totals add up, its ratios are right and it read the data through
the library."""

import contextlib
import io
import os
import textwrap
import unittest

from gads.run import main
from tests.helpers import Account


class ScriptTests(Account):
    def setUp(self):
        super().setUp()
        self.pull("campaign_daily", "2026-12-07", "2026-12-13", self.campaign_days(7, 7, cost=100.0, installs=4))
        self.pull("campaign_daily", "2026-11-30", "2026-12-06", self.campaign_days(30, 1, month="2026-11")
                  + self.campaign_days(1, 6, cost=80.0))

    def run_script(self, body):
        path = self.data.parent / "question.py"
        path.write_text("from gads import *\n" + textwrap.dedent(body))
        out, err = io.StringIO(), io.StringIO()
        here = os.getcwd()
        os.chdir(self.data)   # as run.py does
        self.addCleanup(os.chdir, here)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(str(path))
        return code, out.getvalue(), err.getvalue()

    def test_a_right_breakdown_is_shown_with_what_was_checked(self):
        code, out, err = self.run_script("""
            output(cpa(load("campaign_daily", periods.last_week()), by="campaign_name"), "CPA by campaign")
        """)
        self.assertEqual(code, 0, err)
        self.assertIn("## CPA by campaign", out)
        self.assertIn("cost, goal_conversions add up to campaign_daily 2026-12-07..2026-12-13", out)
        self.assertIn("1 ratios recomputed (cpa)", out)

    def test_two_weeks_side_by_side_pass(self):
        code, out, err = self.run_script("""
            now = totals(load("campaign_daily", periods.last_week()), by="campaign_name")
            before = totals(load("campaign_daily", periods.week_before_last()), by="campaign_name")
            both = now.merge(before, on="campaign_name", suffixes=("", "_before"))
            both["cost_change_percent"] = (both["cost"] / both["cost_before"] - 1) * 100
            output(both, "Week on week")
        """)
        self.assertEqual(code, 0, err)
        self.assertIn("add up to campaign_daily 2026-11-30..2026-12-06", out)

    def test_a_name_between_underscores_is_found_and_listed(self):
        self.pull("campaign_daily", "2026-12-07", "2026-12-13", self.campaign_days(
            7, 7, campaigns=("App_Mumbai_Install", "App_Pune_Install")), run="20261215T100000")
        code, out, err = self.run_script("""
            output(totals(named(load("campaign_daily", periods.last_week()), "mumbai"), by="matched"), "City", part=True)
        """)
        self.assertEqual(code, 0, err)
        self.assertIn("Names with 'mumbai': App_Mumbai_Install.", out)
        self.assertIn("| mumbai | 7 | 28 | 7000 |", out)
        code, out, err = self.run_script("""
            named(load("campaign_daily", periods.last_week()), "Mumbay")
        """)
        self.assertEqual(code, 1)
        self.assertIn("Close words in the names: mumbai", err)

    def test_an_empty_table_says_to_check_the_filter(self):
        code, out, err = self.run_script("""
            output(load("campaign_daily", periods.last_week()).head(0), "None", part=True)
        """)
        self.assertEqual(code, 0, err)
        self.assertIn("filter may have matched nothing", out)

    def test_rows_counted_twice_are_refused(self):
        code, out, err = self.run_script("""
            import pandas as pd
            week = load("campaign_daily", periods.last_week())
            output(totals(pd.concat([week, week]), by="campaign_name"), "Doubled")
        """)
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("counted twice", err)

    def test_an_averaged_ratio_is_refused(self):
        code, _, err = self.run_script("""
            week = load("campaign_daily", periods.last_week())
            week["cpa"] = week["cost"] / week["installs"]
            week.loc[0, "cpa"] = 1
            table = week.groupby("campaign_name", as_index=False).agg(cost=("cost", "sum"),
                installs=("installs", "sum"), cpa=("cpa", "mean"))
            output(table, "CPA averaged")
        """)
        self.assertEqual(code, 1)
        self.assertIn("cpa doesn't match", err)

    def test_a_part_must_say_so_and_then_passes(self):
        body = """
            table = cpa(load("campaign_daily", periods.last_week()), by="campaign_name")
            output(table.head(1), "Top campaign"{})
        """
        code, _, err = self.run_script(body.format(""))
        self.assertEqual(code, 1)
        self.assertIn("part=True", err)
        code, out, err = self.run_script(body.format(", part=True"))
        self.assertEqual(code, 0, err)
        self.assertIn("within the data's totals", out)

    def test_reading_the_pulled_files_directly_is_refused(self):
        code, _, err = self.run_script("""
            import glob, pandas as pd
            files = glob.glob("raw/campaign_daily/*.csv")
            output(pd.concat(pd.read_csv(f) for f in files), "Read directly")
        """)
        self.assertEqual(code, 1)
        self.assertIn("gads.load", err)

    def test_a_missing_period_says_what_to_fetch(self):
        code, _, err = self.run_script("""
            load("campaign_daily", periods.between("2026-11-20", "2026-12-13"))
        """)
        self.assertEqual(code, 1)
        self.assertIn("fetch --query campaign_daily", err)

    def test_printed_numbers_are_marked_unchecked(self):
        code, out, _ = self.run_script("""
            print("cost was", load("campaign_daily", periods.last_week())["cost"].sum())
        """)
        self.assertEqual(code, 0)
        self.assertIn("not checked", out)


if __name__ == "__main__":
    unittest.main()

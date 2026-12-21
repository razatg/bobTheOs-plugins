"""The library a script reads data with: every day once, the newer pull winning, and a missing day stopping it."""

import unittest

from gads import cpa, load, periods, totals
from gads.data import LoadError
from tests.helpers import Account


class LoadTests(Account):
    def test_overlapping_pulls_count_each_day_once_and_the_newer_wins(self):
        self.pull("campaign_daily", "2026-12-07", "2026-12-13", self.campaign_days(7, 7, cost=100.0))
        self.pull("campaign_daily", "2026-12-10", "2026-12-16", self.campaign_days(10, 7, cost=150.0),
                  run="20261216T080000")
        week = load("campaign_daily", periods.last_week())
        self.assertEqual(len(week), 14)                       # 7 days x 2 campaigns, nothing twice
        self.assertEqual(week["cost"].sum(), 3 * 2 * 100 + 4 * 2 * 150)

    def test_a_missing_day_stops_with_what_to_fetch(self):
        self.pull("campaign_daily", "2026-12-07", "2026-12-11", self.campaign_days(7, 5))
        with self.assertRaisesRegex(LoadError, r"2026-12-12\.\.2026-12-13.*--from 2026-12-12 --to 2026-12-13"):
            load("campaign_daily", periods.last_week())

    def test_a_whole_period_query_needs_a_pull_of_exactly_that_period(self):
        row = {"campaign_id": "1", "campaign_name": "Brand", "network": "SEARCH", "cost": 10, "installs": 1}
        self.pull("campaign_network_period", "2026-12-01", "2026-12-13", [row])
        with self.assertRaisesRegex(LoadError, "exactly 2026-12-07..2026-12-13"):
            load("campaign_network_period", periods.last_week())
        self.pull("campaign_network_period", "2026-12-07", "2026-12-13", [row])
        self.assertEqual(load("campaign_network_period", periods.last_week())["cost"].sum(), 10)

    def test_the_bids_of_now_are_read_with_latest(self):
        with self.assertRaisesRegex(LoadError, "latest"):
            load("bid_budget_inputs", periods.last_week())

    def test_ids_stay_text_and_metrics_are_numbers(self):
        self.pull("campaign_daily", "2026-12-07", "2026-12-13", self.campaign_days(7, 7))
        week = load("campaign_daily", periods.last_week())
        self.assertEqual(week["campaign_id"].iloc[0], "1")
        self.assertEqual(week["clicks"].dtype.kind, "i")


class MetricTests(Account):
    def test_cpa_divides_totals_by_the_accounts_goal(self):
        self.pull("campaign_daily", "2026-12-07", "2026-12-13", self.campaign_days(7, 7, cost=100.0, installs=4))
        table = cpa(load("campaign_daily", periods.last_week()), by="campaign_name")
        self.assertEqual(list(table["cpa"]), [25.0, 25.0])   # primary goal: installs
        self.assertAlmostEqual(totals(load("campaign_daily", periods.last_week()))["ctr_percent"].iloc[0], 5.0)


class PeriodTests(Account):
    def test_named_periods_resolve_against_today(self):
        self.assertEqual(str(periods.last_week()), "2026-12-07..2026-12-13")
        self.assertEqual(str(periods.week_before_last()), "2026-11-30..2026-12-06")
        self.assertEqual(str(periods.month_to_date()), "2026-12-01..2026-12-15")
        self.assertEqual(str(periods.same_days_last_month()), "2026-11-01..2026-11-15")
        self.assertEqual(str(periods.last_days(7)), "2026-12-09..2026-12-15")
        self.assertEqual(str(periods.iso_week(50, 2026)), "2026-12-07..2026-12-13")


if __name__ == "__main__":
    unittest.main()

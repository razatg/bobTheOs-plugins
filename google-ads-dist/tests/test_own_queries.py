"""The agent's own Google Ads query (fetch --gaql): checked before it runs, kept with the account, limited in rows,
and read with load() and the checks like any dataset. A failed pull says why; an example runs as it is; a script's
saved table is a changes file as it is."""

import argparse
import contextlib
import csv
import io
import os
import subprocess
import textwrap
from pathlib import Path
from unittest import mock

from commands import fetch, gaql
from commands.errors import CommandError
from commands.given import given
from gads.data import datasets
from gads.run import main, script_path
from tests.helpers import Account

LOW_TEXT = """\
SELECT ad_group_ad.ad.id AS ad_id, campaign.name AS campaign_name, asset.text_asset.text AS asset_text,
  ad_group_ad_asset_view.field_type AS field_type, metrics.impressions AS impressions, metrics.clicks AS clicks,
  metrics.cost_micros / 1000000 AS cost, metrics.biddable_app_install_conversions AS installs
FROM ad_group_ad_asset_view
WHERE ad_group_ad_asset_view.performance_label = "LOW"
  AND metrics.impressions > 10000
  AND segments.date BETWEEN "{start_date}" AND "{end_date}"
"""


def args(**given):
    defaults = {"query": None, "gaql": None, "from_date": None, "to": None, "days": None, "all": False,
                "again": False}
    return argparse.Namespace(**{**defaults, **given})


def quiet(call, *arguments):
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        try:
            return call(*arguments), err.getvalue()
        except CommandError:
            return None, err.getvalue()


class OwnQueryTests(Account):
    def write(self, name, text):
        path = self.data.parent / name
        path.write_text(text)
        return str(path)

    def test_a_good_query_is_kept_with_the_account_and_becomes_a_dataset(self):
        name, err = quiet(gaql.own_query, self.write("low_text.sql", LOW_TEXT))
        self.assertEqual((name, err), ("low_text", ""))
        self.assertTrue((self.data / "raw" / "low_text" / "query.sql").is_file())
        self.assertIn("low_text", datasets())
        rendered = fetch._render("low_text", *fetch._range(args(from_date="2026-12-01", to="2026-12-14"), None))
        self.assertIn('BETWEEN "2026-12-01" AND "2026-12-14"', rendered)
        self.assertTrue(rendered.endswith(f"LIMIT {gaql.ROW_LIMIT + 1}"))

    def test_each_rule_is_named_when_a_query_breaks_it(self):
        cases = {
            "campaign_daily": (LOW_TEXT, "one of the plugin's own queries"),
            "Bad-Name": (LOW_TEXT, "lower-case letters"),
            "no_select": ("DELETE FROM campaign", "one SELECT query only"),
            "other_resource": (LOW_TEXT.replace("ad_group_ad_asset_view\nWHERE", "customer_client\nWHERE"),
                               "FROM one of:"),
            "no_dates": (LOW_TEXT.replace('BETWEEN "{start_date}" AND "{end_date}"', "DURING LAST_7_DAYS"),
                         "take the dates"),
            "odd_fill": (LOW_TEXT.replace("10000", "{min}"), "may be filled in"),
            "unnamed": (LOW_TEXT.replace("metrics.clicks AS clicks", "metrics.clicks"), "name every column"),
            "limited": (LOW_TEXT + "LIMIT 10", "leave LIMIT out"),
            "daily_rows": (LOW_TEXT.replace("SELECT ", "SELECT segments.date AS date, "), "ending in _daily"),
        }
        for name, (text, said) in cases.items():
            with self.subTest(name):
                self.assertTrue(any(said in problem for problem in gaql.problems_in(name, text)),
                                gaql.problems_in(name, text))
        self.assertEqual(gaql.problems_in("low_text", LOW_TEXT), [])

    def test_fetch_gaql_pulls_the_query_and_load_reads_it_with_the_checks(self):
        rows = [{"ad_id": "111122223333", "campaign_name": "Brand", "asset_text": "Ride, free", "field_type": "HEADLINE",
                 "impressions": 42000, "clicks": 900, "cost": 3100.5, "installs": 120}]
        self.pulled(rows, args(gaql=self.write("low_text.sql", LOW_TEXT), from_date="2026-12-07", to="2026-12-13"))
        code, out, err = self.script("""
            week = load("low_text", periods.between("2026-12-07", "2026-12-13"))
            output(week[["ad_id", "asset_text", "cost", "installs"]], "LOW text")
        """)
        self.assertEqual(code, 0, err)
        self.assertIn("111122223333", out)
        self.assertIn("Checked: cost, installs", out)

    def test_an_own_query_over_the_row_limit_keeps_nothing(self):
        rows = [{"ad_id": str(n), "campaign_name": "Brand", "asset_text": "x", "field_type": "HEADLINE",
                 "impressions": 1, "clicks": 0, "cost": 0, "installs": 0} for n in range(4)]
        with mock.patch.object(fetch, "ROW_LIMIT", 3):
            _, err = self.pulled(rows, args(gaql=self.write("low_text.sql", LOW_TEXT), days=7))
        self.assertIn("more than 3 rows, so nothing was kept", err)
        self.assertEqual(list((self.data / "raw" / "low_text").glob("*.csv")), [])

    def test_a_pull_killed_or_failing_says_why_without_the_log_lines(self):
        _, err = quiet(fetch._failed, "creative_asset_daily", "[2026-12-31][garf][INFO] Executing script: q.sql\n", -9)
        self.assertIn("stopped before it finished (signal 9), most often because it ran out of memory", err)
        _, err = quiet(fetch._failed, "q", "[x][garf][INFO] Executing\nGoogleAdsException: FIELD_NOT_SELECTABLE\n", 1)
        self.assertIn("FIELD_NOT_SELECTABLE", err)
        self.assertNotIn("Executing", err)

    def test_an_example_runs_by_its_name_or_its_path_in_the_plugin(self):
        self.assertEqual(script_path("bid_recommendations.py").name, "bid_recommendations.py")
        self.assertIsNotNone(script_path("skills/google-ads-dist/examples/bid_recommendations.py"))
        self.assertIsNone(script_path("../../../etc/passwd.py"))
        self.assertIsNone(script_path("no_such_example.py"))

    def test_a_saved_script_table_is_a_changes_file_as_it_is(self):
        table = self.data / "edits.csv"
        with table.open("w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["campaign_name", "ad_id", "field", "old", "new", "source", "rationale", "impressions"])
            writer.writerow(["Brand", "111122223333", "HEADLINE", "Ride, free", "Ride free today", "written", "LOW", 42000])
        row = given(str(table), "rows of ad_id, field, old, new")[0]
        self.assertEqual((row["ad_id"], row["old"], row["new"]), ("111122223333", "Ride, free", "Ride free today"))

    def pulled(self, rows, fetch_args):
        def garf(command, **_):
            out = Path(next(part.split("=", 1)[1] for part in command if part.startswith("--csv.destination-folder=")))
            out.mkdir(parents=True)
            with (out / "q.csv").open("w", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            return subprocess.CompletedProcess(command, 0, "", "")

        with mock.patch.object(fetch, "_config", return_value="config.yaml"), \
                mock.patch.object(fetch.subprocess, "run", garf):
            return quiet(fetch.fetch, fetch_args)

    def script(self, body):
        path = self.data.parent / "question.py"
        path.write_text("from gads import *\n" + textwrap.dedent(body))
        out, err = io.StringIO(), io.StringIO()
        here = os.getcwd()
        os.chdir(self.data)
        self.addCleanup(os.chdir, here)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(str(path))
        return code, out.getvalue(), err.getvalue()



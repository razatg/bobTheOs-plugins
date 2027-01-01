"""The plugin's own test: no key, no network, made-up data only. The skill's example scripts run in it too."""

import contextlib
import datetime as dt
import io
import json
import os
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

from googleapiclient.http import HttpMockSequence

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))

import cli
from commands.client import Dv360Error, Google, load_key
from commands.queries import Queries, parse
from dv360 import budgets, periods
from dv360.datasets import REPORTS
from dv360.periods import between

FIXTURES = HERE / "fixtures"
EXAMPLES = HERE.parent / "skills" / "dv-360" / "examples"
WEEK = between("2026-12-07", "2026-12-13")
DELIVERY, LOSS = REPORTS["delivery_daily"], REPORTS["impression_loss_period"]
NO_ROWS = "No data returned by the reporting service.\n"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text()


def dates(start: str, end: str) -> dict:
    def part(text: str) -> dict:
        year, month, day = map(int, text.split("-"))
        return {"year": year, "month": month, "day": day}
    return {"startDate": part(start), "endDate": part(end)}


def order(number: int, name: str, campaign: int, micros: int, start: str, end: str, **more) -> dict:
    return {"insertionOrderId": str(number), "displayName": name, "campaignId": str(campaign),
            "entityStatus": "ENTITY_STATUS_ACTIVE", "pacing": {"pacingType": "PACING_TYPE_EVEN"},
            "budget": {"budgetUnit": "BUDGET_UNIT_CURRENCY", "budgetSegments": [
                {"budgetAmountMicros": str(micros), "dateRange": dates(start, end)}]}, **more}


class FakeGoogle:
    """Google as the plugin sees it: saved queries, reports that take two looks, and an advertiser's budgets."""

    email = "robot@example.iam.gserviceaccount.com"

    def __init__(self, refuse=(), looks=2, files=None):
        self.refuse, self.looks, self.files = refuse, looks, files or {}
        self.saved, self.created, self.runs, self.seen = {}, [], [], {}

    def list_queries(self):
        return [{"queryId": q, "metadata": body["metadata"]} for q, body in self.saved.items()]

    def create_query(self, body):
        if body["params"]["type"] in self.refuse:
            raise Dv360Error("not with this type", 400)
        number = str(len(self.created) + 1)
        self.created.append(body)
        self.saved[number] = body
        return number

    def run_query(self, query, data_range):
        if query not in self.saved:
            raise Dv360Error("gone", 404)
        self.runs.append((query, data_range))
        return f"r{len(self.runs)}"

    def report(self, query, report):
        self.seen[report] = self.seen.get(report, 0) + 1
        if self.seen[report] < self.looks:
            return {"metadata": {"status": {"state": "RUNNING"}}}
        return {"metadata": {"status": {"state": "DONE"}, "googleCloudStoragePath": f"{query}/{report}"}}

    def download(self, url):
        query, report = url.split("/")
        kind = self.saved[query]["metadata"]["title"].split(" | ")[2]
        start = self.runs[int(report[1:]) - 1][1]["customStartDate"]
        if kind in self.files:
            return self.files[kind].encode()
        if kind == "delivery" and start["month"] == 11:
            return fixture("delivery-before.csv").encode()
        return fixture("reach.csv" if kind.startswith("reach") else f"{kind}.csv").encode()

    def advertiser(self, advertiser):
        return {"displayName": "Example", "generalConfig": {"currencyCode": "INR", "timeZone": "Asia/Kolkata"}}

    def campaigns(self, advertiser):
        return [{"campaignId": "11", "displayName": "Example Launch"},
                {"campaignId": "12", "displayName": "Example Always-on"}]

    def insertion_orders(self, advertiser):
        return [order(101, "Example IO A", 11, 31_000_000_000, "2026-12-01", "2026-12-31"),     # 1,000 a day
                order(102, "Example IO B", 12, 10_000_000_000, "2026-12-13", "2026-12-22"),     # 1 day of it
                order(103, "Example IO Silent", 12, 7_000_000_000, "2026-12-07", "2026-12-13",
                      entityStatus="ENTITY_STATUS_PAUSED"),
                order(104, "Example IO Later", 12, 7_000_000_000, "2027-01-01", "2027-01-31")]

    def line_items(self, advertiser):
        base = {"campaignId": "11", "insertionOrderId": "101", "entityStatus": "ENTITY_STATUS_ACTIVE",
                "flight": {"dateRange": dates("2026-12-07", "2026-12-20")}}
        kind = "LINE_ITEM_BUDGET_ALLOCATION_TYPE_"
        return [{**base, "lineItemId": "1001", "displayName": "Example LI 1", "budget": {
                    "budgetAllocationType": kind + "FIXED", "budgetUnit": "BUDGET_UNIT_IMPRESSIONS",
                    "maxAmount": "40000"}},
                {**base, "lineItemId": "1002", "displayName": "Example LI 2",
                 "lineItemType": "LINE_ITEM_TYPE_YOUTUBE_AND_PARTNERS_REACH", "budget": {
                    "budgetAllocationType": kind + "UNLIMITED", "budgetUnit": "BUDGET_UNIT_CURRENCY"}}]


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        env = mock.patch.dict(os.environ, {"BOB_DATA_DIR": str(self.folder), "BOB_RESOURCE_ID": "555",
                                           "BOB_TODAY": "2026-12-15", "DV360_SERVICE_ACCOUNT": ""})
        env.start()
        self.addCleanup(env.stop)

    def run_command(self, google, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv), google=google, sleep=lambda seconds: None)
        return code, out.getvalue() + err.getvalue()

    def fetch(self, google, query, period=WEEK, *more):
        return self.run_command(google, "fetch", "--query", query, "--from", str(period.start), "--to",
                                str(period.end), *more)

    def script(self, body):
        file = self.folder / "question.py"
        file.write_text("from dv360 import *\n" + textwrap.dedent(body))
        return self.run_command(None, "script", "--file", str(file))

    def queries(self, google, advertiser="555", **more):
        return Queries(google, advertiser, self.folder / advertiser, sleep=lambda seconds: None, **more)


class SavedQueries(Case):
    def test_one_query_serves_every_period_with_the_exact_dates(self):
        google = FakeGoogle()
        self.queries(google).fetch(DELIVERY, WEEK)
        self.queries(google).fetch(DELIVERY, WEEK.before())
        self.assertEqual((len(google.created), len(google.runs)), (1, 2))
        self.assertEqual(google.runs[0][1], {"range": "CUSTOM_DATES",
                         "customStartDate": {"year": 2026, "month": 12, "day": 7},
                         "customEndDate": {"year": 2026, "month": 12, "day": 13}})

    def test_the_queries_of_version_2_are_still_the_same_ones(self):
        self.assertEqual([DELIVERY.title("555", "STANDARD"), LOSS.title("555", "STANDARD")], [
            "bob-dv360 | 555 | delivery | 1f20d82f79", "bob-dv360 | 555 | impression-loss | 9d3312c87d"])

    def test_another_advertiser_never_gets_this_ones_query(self):
        google = FakeGoogle()
        for advertiser in ("555", "777"):
            self.queries(google, advertiser).fetch(DELIVERY, WEEK)
        self.assertEqual([b["params"]["filters"][0]["value"] for b in google.created], ["555", "777"])

    def test_a_lost_note_is_found_again_by_title_and_a_deleted_query_is_made_again(self):
        google = FakeGoogle()
        self.queries(google).fetch(DELIVERY, WEEK)
        (self.folder / "555" / "queries.json").unlink()
        self.queries(google).fetch(DELIVERY, WEEK)
        self.assertEqual(len(google.created), 1)
        google.saved.clear()
        self.queries(google).fetch(DELIVERY, WEEK)
        self.assertEqual(len(google.created), 2)

    def test_a_slow_report_is_picked_up_not_started_again(self):
        google, now = FakeGoogle(looks=100), [0.0]

        def clock():
            now[0] += 400
            return now[0]
        with self.assertRaisesRegex(Dv360Error, "still making the report"):
            self.queries(google, clock=clock).fetch(DELIVERY, WEEK)
        google.looks = 1
        self.assertEqual(len(self.queries(google).fetch(DELIVERY, WEEK).rows), 4)
        self.assertEqual(len(google.runs), 1)

    def test_impression_loss_tries_the_next_report_type_and_remembers_it(self):
        google = FakeGoogle(refuse=("STANDARD",))
        for _ in range(2):
            self.assertEqual(len(self.queries(google).fetch(LOSS, WEEK).rows), 3)
            google.refuse = ()
        self.assertEqual([b["params"]["type"] for b in google.created], ["INVENTORY_AVAILABILITY"])
        with self.assertRaisesRegex(Dv360Error, "STANDARD: .*INVENTORY_AVAILABILITY: "):
            self.queries(FakeGoogle(refuse=LOSS.types), "888").fetch(LOSS, WEEK)


class Files(unittest.TestCase):
    def test_rows_total_and_the_notes_after_them(self):
        rows, total = parse(fixture("delivery.csv"), DELIVERY)
        self.assertEqual((len(rows), rows[0]["impressions"], rows[0]["date"]), (4, 10000.0, "2026-12-07"))
        self.assertEqual(total["spend"], 13050.0)
        rows, total = parse(fixture("youtube-hourly.csv"), REPORTS["youtube_hourly"])
        self.assertEqual((rows[0]["hour"], total["impressions"]), (0, sum(r["impressions"] for r in rows)))

    def test_no_data_and_unknown_headings(self):
        head = fixture("delivery.csv").splitlines()[0]
        self.assertEqual(parse(head + "\n\n" + NO_ROWS, DELIVERY), ([], None))
        self.assertEqual(parse("", DELIVERY), ([], None))
        with self.assertRaisesRegex(Dv360Error, "no column Clicks"):
            parse(head.replace("Clicks", "Taps") + "\n", DELIVERY)


class Fetching(Case):
    def test_pulled_once_a_day_unless_again(self):
        google = FakeGoogle()
        self.assertIn("4 rows", self.fetch(google, "delivery_daily")[1])
        self.assertIn("current (pulled today at", self.fetch(google, "delivery_daily")[1])
        self.assertEqual(len(google.runs), 1)
        self.fetch(google, "delivery_daily", WEEK, "--again")
        with mock.patch.dict(os.environ, {"BOB_TODAY": "2026-12-16"}):
            self.fetch(google, "delivery_daily")
        self.assertEqual(len(google.runs), 3)

    def test_an_empty_loss_report_is_never_no_loss_and_is_asked_for_again(self):
        head = fixture("impression-loss.csv").splitlines()[0]
        google = FakeGoogle(refuse=("INVENTORY_AVAILABILITY",), files={"impression-loss": f"{head}\n\n{NO_ROWS}"})
        code, text = self.fetch(google, "impression_loss_period")
        self.assertEqual(code, 0)
        for said in ("not 'no loss'", "STANDARD: empty", "INVENTORY_AVAILABILITY: refused", "YouTube"):
            self.assertIn(said, text)
        code, text = self.script('output(totals(load("impression_loss_period", "2026-12-07..2026-12-13")), "Loss")')
        self.assertEqual(code, 1)
        self.assertIn("not 'no loss'", text)
        self.fetch(google, "impression_loss_period")
        self.assertEqual(len(google.runs), 2)

    def test_rows_that_miss_googles_total_or_mix_currencies_are_not_saved(self):
        good = fixture("delivery.csv")
        for wrong, said in ((good.replace("36000,200", "99000,200"), "Google's total is 99,000"),
                            (good.replace("LI 1,INR", "LI 1,USD"), "mixes currencies")):
            code, text = self.fetch(FakeGoogle(files={"delivery": wrong}), "delivery_daily")
            self.assertEqual(code, 2)
            self.assertIn(said, text)
        self.assertFalse((self.folder / "555" / "pulls").exists())

    def test_dates_and_names_are_checked_before_the_key(self):
        for argv, said in ((("--query", "nothing"), "name a dataset"), ((), "name a dataset"),
                           (("--query", "youtube_hourly", "--days", "32"), "at most 31 days"),
                           (("--query", "reach_campaign_period", "--days", "93"), "at most 92 days"),
                           (("--query", "delivery_daily", "--to", "2026-12-16"), "after today"),
                           (("--query", "delivery_daily", "--from", "monday"), "not a date"),
                           (("--query", "delivery_daily", "--from", "2026-12-15"), "starts on or before")):
            code, text = self.run_command(None, "fetch", *argv)
            self.assertEqual(code, 2)
            self.assertIn(said, text)

    def test_what_is_missing_is_said(self):
        self.assertIn("not connected", self.run_command(None, "fetch", "--all")[1])
        with mock.patch.dict(os.environ, {"BOB_RESOURCE_ID": ""}):
            self.assertIn("no DV360 advertiser", self.run_command(FakeGoogle(), "fetch", "--all")[1])
            self.assertIn("no DV360 advertiser", self.script("inventory()")[1])

    def test_a_bad_key_is_refused_without_printing_it(self):
        file = self.folder / "key.json"
        for content in ("SECRET not json", json.dumps({"type": "authorized_user", "x": "SECRET"})):
            file.write_text(content)
            with self.assertRaises(Dv360Error) as caught:
                load_key({"DV360_SERVICE_ACCOUNT": str(file)})
            self.assertNotIn("SECRET", str(caught.exception))

    def test_check_setup(self):
        code, text = self.run_command(FakeGoogle(), "check-setup")
        self.assertEqual(code, 0)
        self.assertIn("Everything answers.", text)
        code, text = self.run_command(FakeGoogle(refuse=("YOUTUBE",)), "check-setup")
        self.assertEqual(code, 1)
        self.assertIn("| youtube_hourly | FAILED |", text)


class Scripts(Case):
    def test_a_right_breakdown_is_shown_with_its_source(self):
        self.fetch(FakeGoogle(), "delivery_daily")
        code, text = self.script('output(totals(load("delivery_daily", periods.last_week()), by="campaign"), "Week")')
        self.assertEqual(code, 0, text)
        self.assertIn("| Example Launch | 30,000 | 200 | 4,000 | 10 |", text)
        self.assertIn("spend add up to delivery_daily 2026-12-07..2026-12-13", text.replace(", conversions", ""))
        self.assertIn("money in INR", text)

    def test_wrong_tables_and_direct_reads_are_refused(self):
        self.fetch(FakeGoogle(), "delivery_daily")
        file = next((self.folder / "555" / "pulls" / "delivery_daily").glob("*.csv"))
        week = 'week = load("delivery_daily", periods.last_week())\n'
        for body, said in (
                ("import pandas as pd\noutput(totals(pd.concat([week, week])), 'Doubled')", "counted twice"),
                ("output(totals(week, by='campaign').head(1), 'Top')", "part=True"),
                ("t = totals(week, by='campaign')\nt['cpm'] = 1.0\noutput(t, 'Wrong')", "cpm doesn't match"),
                (f"import os\nos.listdir('{self.folder}/555/pulls/delivery_daily')", "dv360.load"),
                (f"import pandas as pd\npd.read_csv('{file}')", "dv360.load")):
            code, text = self.script(week + body)
            self.assertEqual(code, 1, body)
            self.assertIn(said, text)

    def test_a_missing_day_or_one_pulled_before_it_ended_must_be_fetched(self):
        google = FakeGoogle()
        self.fetch(google, "delivery_daily", between("2026-12-07", "2026-12-15"))
        body = 'load("delivery_daily", "{}")'
        self.assertEqual(self.script(body.format("2026-12-07..2026-12-15"))[0], 0)       # today, pulled today
        self.assertIn("--from 2026-12-05 --to 2026-12-06", self.script(body.format("2026-12-05..2026-12-08"))[1])
        with mock.patch.dict(os.environ, {"BOB_TODAY": "2026-12-20"}):
            self.assertIn("--from 2026-12-15 --to 2026-12-15", self.script(body.format("2026-12-07..2026-12-15"))[1])
            self.assertEqual(self.script(body.format("2026-12-07..2026-12-14"))[0], 0)

    def test_overlapping_pulls_count_a_day_once(self):
        self.fetch(FakeGoogle(), "delivery_daily")
        with mock.patch.dict(os.environ, {"BOB_TODAY": "2026-12-16"}):
            self.fetch(FakeGoogle(), "delivery_daily", between("2026-12-08", "2026-12-14"))
            code, text = self.script('print(load("delivery_daily", "2026-12-07..2026-12-14")["spend"].sum())')
        self.assertIn("13050.0", text)

    def test_reach_keeps_missing_apart_from_zero(self):
        self.fetch(FakeGoogle(), "reach_campaign_period")
        text = self.script('output(load("reach_campaign_period", periods.last_week()), "Reach")')[1]
        self.assertIn("| 11 | Example Launch | 12,000 | 2.50 |", text)
        self.assertIn("| 12 | Example Always-on |  |  |", text)

    def test_hours_with_no_ads_are_put_back(self):
        self.fetch(FakeGoogle(), "youtube_hourly")
        text = self.script("""
            full = every_hour(load("youtube_hourly", periods.last_week()), periods.last_week())
            print(len(full), int((full["impressions"] == 0).sum()))
            output(totals(full, by="hour"), "By hour")
        """)[1]
        self.assertIn(f"{7 * 24} {7 * 24 - 34}", text)
        self.assertIn("impressions, spend, views add up", text)

    def test_every_example_passes_its_checks(self):
        google = FakeGoogle()
        self.run_command(google, "fetch", "--all")
        self.fetch(google, "youtube_hourly", periods.last_days(14))
        self.fetch(google, "impression_loss_period")
        for example in sorted(EXAMPLES.glob("*.py")):
            with self.subTest(example.name):
                code, text = self.run_command(None, "script", "--file", str(example))
                self.assertEqual(code, 0, text)
                self.assertIn("Checked:", text)
        text = self.run_command(None, "script", "--file", str(EXAMPLES / "youtube_hours.py"))[1]
        # Peak at 9 pm, back at midnight, then nothing after 9 am on the 8th.
        self.assertIn("| Example LI 2 | 2026-12-08 | 9 | 158 | 21 | 1 |", text)


class OwnReports(Case):
    IO_DAILY = ("Date,Insertion Order ID,Insertion Order,Advertiser Currency,Impressions,Revenue (Adv Currency)\n"
                "2026/12/07,101,Example IO A,INR,10000,1000.00\n2026/12/08,101,Example IO A,INR,20000,3000.00\n"
                "2026/12/08,102,Example IO B,INR,5000,9000.00\n,,,,35000,13000.00\n")

    def report(self, name, given):
        path = self.folder / name
        path.write_text(json.dumps(given))
        return str(path)

    def test_an_own_report_is_pulled_kept_and_loaded_with_the_checks(self):
        google = FakeGoogle(files={"io-daily": self.IO_DAILY})
        file = self.report("io_daily.json", {"type": "STANDARD", "metrics": ["impressions", "spend"],
                                             "dimensions": ["date", "insertion_order_id", "insertion_order", "currency"]})
        code, text = self.run_command(google, "fetch", "--report", file, "--from", "2026-12-07", "--to", "2026-12-13")
        self.assertEqual(code, 0, text)
        self.assertIn("io_daily, 2026-12-07..2026-12-13: 3 rows", text)
        self.assertEqual(google.created[0]["params"]["groupBys"],
                         ["FILTER_DATE", "FILTER_INSERTION_ORDER", "FILTER_INSERTION_ORDER_NAME",
                          "FILTER_ADVERTISER_CURRENCY"])
        code, text = self.script("""
            week = load("io_daily", periods.between("2026-12-07", "2026-12-13"))
            output(week.groupby("insertion_order", as_index=False)[["impressions", "spend"]].sum(), "By IO")
        """)
        self.assertEqual(code, 0, text)
        self.assertIn("| Example IO B | 5,000 | 9,000", text.replace(".00", ""))
        self.assertIn("Checked:", text)
        code, text = self.fetch(google, "io_daily")          # pulled again by its name
        self.assertIn("current (pulled today at", text)

    def test_each_rule_is_named_when_a_report_breaks_it(self):
        base = {"type": "STANDARD", "dimensions": ["insertion_order", "currency"], "metrics": ["spend"]}
        cases = {
            "delivery_daily": (base, "one of the plugin's own datasets"),
            "bad_type": ({**base, "type": "ANYTHING"}, "type is one of"),
            "odd_column": ({**base, "dimensions": ["insertion_order", "currency", "city"]}, "not city"),
            "no_metric": ({**base, "metrics": []}, "metrics: a list"),
            "no_currency": ({**base, "dimensions": ["insertion_order"]}, "currency dimension"),
            "by_day": ({**base, "dimensions": ["date", "insertion_order", "currency"]}, "ending in _daily"),
            "filtered": ({**base, "filters": {"x": 1}}, "not filters"),
        }
        for name, (given, said) in cases.items():
            with self.subTest(name):
                code, text = self.run_command(FakeGoogle(), "fetch", "--report", self.report(f"{name}.json", given))
                self.assertEqual(code, 2)
                self.assertIn(said, text)

    def test_an_example_runs_by_its_name(self):
        google = FakeGoogle()
        self.run_command(google, "fetch", "--all")
        code, text = self.run_command(None, "script", "--file", "budget_pacing.py")
        self.assertEqual(code, 0, text)
        self.assertIn("error", self.run_command(None, "script", "--file", "../../etc/x.py")[1])


class Names(Case):
    """The question that went wrong: "has Mumbai or Kochi a pacing issue?", with cities inside underscored names."""

    def setUp(self):
        super().setUp()
        google = FakeGoogle(files={"delivery": fixture("delivery.csv").replace("Example IO A", "Ex_IO_Mumbai_Video")
                                   .replace("Example IO B", "Ex_IO_KOCHI-Bumper")})
        orders = google.insertion_orders("555")
        for item, name in zip(orders, ("Ex_IO_Mumbai_Video", "Ex_IO_KOCHI-Bumper", "Ex_IO_Mumbai_Old")):
            item["displayName"] = name
        google.insertion_orders = lambda advertiser: orders
        self.fetch(google, "delivery_daily")
        self.fetch(google, "budgets")

    def test_pacing_of_cities_inside_underscored_names(self):
        code, text = self.script("""
            table = named(pacing(periods.last_week()), "mumbai", "Kochi")
            output(table[["matched", "insertion_order", "status", "expected", "actual"]], "Cities", part=True)
        """)
        self.assertEqual(code, 0, text)
        for row in ("| Kochi | Ex_IO_KOCHI-Bumper | active | 1,000 | 9,000 |",
                    "| mumbai | Ex_IO_Mumbai_Video | active | 7,000 | 4,000 |",
                    "| mumbai | Ex_IO_Mumbai_Old | paused | 7,000 | 0 |",
                    "Names with 'mumbai': Ex_IO_Mumbai_Old; Ex_IO_Mumbai_Video."):
            self.assertIn(row, text)

    def test_finding_nothing_stops_with_close_spellings(self):
        for asked, said in (("Mumbay", "Close words in the names: mumbai"), ("Zzz", "Some of the names: Ex")):
            code, text = self.script(f'output(named(latest("budgets"), "Kochi", "{asked}"), "Budgets")')
            self.assertEqual(code, 1)
            self.assertIn(said, text)
            self.assertIn("don't report it as no budget", text)
        self.assertIn("needs the text", self.script('named(latest("budgets"))')[1])
        self.assertIn("has no names", self.script('named(inventory(), "Kochi")')[1])

    def test_separators_are_alike_and_a_row_with_both_counts_once(self):
        code, text = self.script("""
            found = named(latest("budgets"), "io kochi", "bumper")
            print(len(found), set(found["matched"]))
        """)
        self.assertIn("1 {'io kochi + bumper'}", text)

    def test_an_empty_table_says_to_check_the_filter(self):
        code, text = self.script("""
            table = latest("budgets")
            output(table[table["insertion_order"].str.contains(r"\\bMumbai\\b")], "Budgets", part=True)
        """)
        self.assertEqual(code, 0, text)
        self.assertIn("filter may have matched nothing", text)


class Budgets(Case):
    def pacing(self, level):
        google = FakeGoogle()
        self.fetch(google, "delivery_daily")
        self.fetch(google, "budgets")
        code, text = self.script(f"""
            table = pacing(periods.last_week(), "{level}")
            output(table, "Pacing")
        """)
        self.assertEqual(code, 0, text)                  # so spend adds up to all that was delivered
        return text

    def test_under_over_and_what_never_delivered(self):
        text = self.pacing("insertion_order")
        line = "| {} | {} | even | INR | {} |"
        self.assertIn(line.format("Example IO A", "active", "31,000 | 2026-12-01 | 2026-12-31 | 7,000 | 4,000 | "
                                  "-3,000 | 57.14"), text)
        self.assertIn("| 1,000 | 9,000 | 8,000 | 900 |", text)
        self.assertIn(line.format("Example IO Silent", "paused", "7,000 | 2026-12-07 | 2026-12-13 | 7,000 | 0 | "
                                  "-7,000 | 0"), text)
        self.assertIn("not found in DV360 (deleted?)", text)
        self.assertNotIn("Example IO Later", text)

    def test_by_campaign_keeps_unbudgeted_spend_out_of_pacing(self):
        text = self.pacing("campaign")
        self.assertIn("| 8,000 | 9,000 | 1,000 | 112.50 | 9,050 | 6,000 | 50.00 more delivered without a budget |", text)

    def test_line_items_in_impressions_and_without_a_budget(self):
        text = self.pacing("line_item")
        self.assertIn("| Example LI 1 | active |  | impressions | 40,000 | 2026-12-07 | 2026-12-20 | 20,000 | 10,000 |",
                      text)
        self.assertIn("no budget of its own (unlimited)", text)
        self.assertIn("youtube_and_partners_reach", self.script('output(latest("budgets"), "Budgets")')[1])

    def test_two_budget_segments_each_count_for_their_own_days(self):
        def part(money, start, end):
            return {"budget": money, "budget_start": start, "budget_end": end, "note": ""}
        found = budgets.expected([part(700.0, "2026-12-01", "2026-12-07"), part(600.0, "2026-12-08", "2026-12-13")],
                                 WEEK)
        self.assertAlmostEqual(found["expected"], 700.0)          # one day at 100, six at 100


class GooglesOwnLibrary(unittest.TestCase):
    """The real client library, with answers made up: the calls exist, and take the arguments we give."""

    def google(self, *answers):
        self.http = HttpMockSequence([({"status": str(status)}, json.dumps(body)) for status, body in answers])
        return Google(http=self.http)

    def test_every_call(self):
        done = {"metadata": {"status": {"state": "DONE"}}}
        google = self.google((200, {"queries": [{"queryId": "1"}], "nextPageToken": "n"}),
                             (200, {"queries": [{"queryId": "2"}]}), (200, {"queryId": "3"}),
                             (200, {"key": {"queryId": "3", "reportId": "4"}}), (200, done), (200, {}),
                             (200, {"campaigns": [{"campaignId": "11"}]}), (200, {"insertionOrders": []}), (200, {}))
        self.assertEqual(len(google.list_queries()), 2)
        self.assertEqual(google.create_query({"metadata": {}}), "3")
        self.assertEqual(google.run_query("3", {"range": "CUSTOM_DATES"}), "4")
        self.assertEqual(google.report("3", "4"), done)
        google.advertiser("555")
        self.assertEqual(google.campaigns("555"), [{"campaignId": "11"}])
        self.assertEqual((google.insertion_orders("555"), google.line_items("555")), ([], []))

    def test_errors_in_plain_words(self):
        with self.assertRaisesRegex(Dv360Error, "both APIs are enabled") as caught:
            self.google((403, {"error": {"message": "no access"}})).advertiser("555")
        self.assertEqual(caught.exception.status, 403)

    def test_a_report_is_only_downloaded_from_google(self):
        with self.assertRaisesRegex(Dv360Error, "outside storage.googleapis.com"):
            self.google().download("https://example.com/report.csv")


if __name__ == "__main__":
    unittest.main()

"""The plugin's own test: no key, no network, made-up data only."""

import contextlib
import datetime as dt
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from googleapiclient.http import HttpMockSequence

import run
from tools import budget
from tools.client import Dv360Error, Google, load_key
from tools.helpers.periods import PeriodError, windows
from tools.queries import DELIVERY, LOSS, Queries, parse

FIXTURES = Path(__file__).with_name("fixtures")
WEEK = (dt.date(2026, 12, 7), dt.date(2026, 12, 13))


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
                {**base, "lineItemId": "1002", "displayName": "Example LI 2", "budget": {
                    "budgetAllocationType": kind + "UNLIMITED", "budgetUnit": "BUDGET_UNIT_CURRENCY"}}]


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        env = mock.patch.dict(os.environ, {"BOB_DATA_DIR": folder.name, "BOB_RESOURCE_ID": "555",
                                           "BOB_TODAY": "2026-12-15", "DV360_SERVICE_ACCOUNT": ""})
        env.start()
        self.addCleanup(env.stop)

    def ask(self, google, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run.main(list(argv), google=google, sleep=lambda seconds: None)
        return code, out.getvalue() + err.getvalue()

    def queries(self, google, advertiser="555", **more):
        return Queries(google, advertiser, self.folder / advertiser, sleep=lambda seconds: None, **more)


class SavedQueries(Case):
    def test_one_query_serves_every_period_and_the_same_day_reuses_the_file(self):
        google = FakeGoogle()
        self.ask(google, "report", "--period", "last week", "--vs", "previous")
        self.ask(google, "report", "--period", "mtd")
        self.assertEqual((len(google.created), len(google.runs)), (1, 4))
        self.ask(google, "report", "--period", "last week")
        self.assertEqual(len(google.runs), 4)
        with mock.patch.dict(os.environ, {"BOB_TODAY": "2026-12-16"}):
            self.ask(google, "report", "--period", "last week")
        self.assertEqual((len(google.created), len(google.runs)), (1, 5))

    def test_another_advertiser_never_gets_this_ones_query(self):
        google = FakeGoogle()
        for advertiser in ("555", "777"):
            self.queries(google, advertiser).fetch(DELIVERY, [WEEK])
        self.assertEqual([b["params"]["filters"][0]["value"] for b in google.created], ["555", "777"])

    def test_a_lost_note_is_found_again_by_title_and_a_deleted_query_is_made_again(self):
        google = FakeGoogle()
        self.queries(google).fetch(DELIVERY, [WEEK])
        (self.folder / "555" / "queries.json").unlink()
        other = (dt.date(2026, 12, 1), dt.date(2026, 12, 2))
        self.queries(google).fetch(DELIVERY, [other])
        self.assertEqual(len(google.created), 1)
        google.saved.clear()
        self.queries(google).fetch(DELIVERY, [(other[0], other[0])])
        self.assertEqual(len(google.created), 2)

    def test_dates_are_sent_exactly(self):
        google = FakeGoogle()
        self.ask(google, "report", "--period", "last week")
        self.assertEqual(google.runs[0][1], {"range": "CUSTOM_DATES",
                         "customStartDate": {"year": 2026, "month": 12, "day": 7},
                         "customEndDate": {"year": 2026, "month": 12, "day": 13}})

    def test_a_slow_report_is_picked_up_not_started_again(self):
        google, now = FakeGoogle(looks=100), [0.0]

        def clock():
            now[0] += 400
            return now[0]
        with self.assertRaisesRegex(Dv360Error, "still making the report"):
            self.queries(google, clock=clock).fetch(DELIVERY, [WEEK])
        google.looks = 1
        self.assertEqual(len(self.queries(google).fetch(DELIVERY, [WEEK])[0].rows), 4)
        self.assertEqual(len(google.runs), 1)

    def test_impression_loss_tries_the_next_report_type_and_remembers_it(self):
        google = FakeGoogle(refuse=("STANDARD",))
        self.assertEqual(self.queries(google).fetch(LOSS, [WEEK])[0].type, "INVENTORY_AVAILABILITY")
        google.refuse = ()
        self.queries(google).fetch(LOSS, [(WEEK[0], WEEK[0])])
        self.assertEqual([b["params"]["type"] for b in google.created], ["INVENTORY_AVAILABILITY"])
        with self.assertRaisesRegex(Dv360Error, "STANDARD: .*INVENTORY_AVAILABILITY: "):
            self.queries(FakeGoogle(refuse=LOSS.types), "888").fetch(LOSS, [WEEK])


class Files(unittest.TestCase):
    def test_rows_total_and_the_notes_after_them(self):
        rows, total = parse(fixture("delivery.csv"), DELIVERY)
        self.assertEqual((len(rows), rows[0]["impressions"], rows[0]["date"]), (4, 10000.0, "2026-12-07"))
        self.assertEqual(total["spend"], 13050.0)

    def test_no_data_and_unknown_headings(self):
        head = fixture("delivery.csv").splitlines()[0]
        self.assertEqual(parse(head + "\nNo data returned by the reporting service.\n", DELIVERY), ([], None))
        self.assertEqual(parse("", DELIVERY), ([], None))
        with self.assertRaisesRegex(Dv360Error, "no column Clicks"):
            parse(head.replace("Clicks", "Taps") + "\n", DELIVERY)


class Commands(Case):
    def test_report_compares_and_says_why_spend_moved(self):
        code, text = self.ask(FakeGoogle(), "report", "--period", "last week", "--vs", "previous")
        self.assertEqual(code, 0)
        self.assertIn("| spend | 13,050.00 | 2,000.00 | +552.5% |", text)
        self.assertIn("+11,050.00: +1,600.00 from the number of impressions, +9,450.00 from CPM", text)
        self.assertNotIn("CHECK FAILED", text)
        self.assertIn("| 2026-12-08 | 25,000 |", self.ask(FakeGoogle(), "report", "--period", "last week",
                                                          "--by", "day")[1])

    def test_report_says_when_rows_do_not_add_up(self):
        wrong = fixture("delivery.csv").replace("36000,200", "99000,200")
        self.assertIn("CHECK FAILED", self.ask(FakeGoogle(files={"delivery": wrong}), "report", "--period",
                                               "last week")[1])

    def test_campaign_filter_by_id_or_name(self):
        for wanted in ("11", "launch"):
            text = self.ask(FakeGoogle(), "report", "--period", "last week", "--campaign", wanted)[1]
            self.assertIn("| spend | 4,000.00 |", text)
            self.assertNotIn("Always-on", text)

    def test_budget_shows_under_over_and_what_never_delivered(self):
        text = self.ask(FakeGoogle(), "budget", "--period", "last week")[1]
        self.assertIn("| Example IO A | active | even | INR | 7,000.00 | 4,000.00 | -3,000.00 | 57.1% |", text)
        self.assertIn("| Example IO B | active | even | INR | 1,000.00 | 9,000.00 | +8,000.00 | 900.0% |", text)
        self.assertIn("| Example IO Silent | paused | even | INR | 7,000.00 | 0.00 | -7,000.00 | 0.0% |", text)
        self.assertIn("| Example IO Gone |  |  | INR | NA | 50.00 | NA | NA | not found in DV360 (deleted?) |", text)
        self.assertNotIn("Example IO Later", text)
        self.assertIn("| underspent, added up | -10,000.00 |", text)
        self.assertIn("| overspent, added up | 8,000.00 |", text)

    def test_budget_by_campaign_keeps_unbudgeted_spend_out_of_pacing(self):
        text = self.ask(FakeGoogle(), "budget", "--period", "last week", "--level", "campaign")[1]
        self.assertIn("| Example Always-on |  | even | INR | 8,000.00 | 9,000.00 | +1,000.00 | 112.5% | "
                      "50.00 more spent without a budget |", text)

    def test_line_items_in_impressions_and_without_a_budget(self):
        text = self.ask(FakeGoogle(), "budget", "--period", "last week", "--level", "line-item")[1]
        self.assertIn("| Example LI 1 | active |  | impressions | 20,000.00 | 10,000.00 | -10,000.00 | 50.0% |", text)
        self.assertIn("| Example LI 2 | active |  | INR | NA | 3,000.00 | NA | NA | no budget of its own (unlimited) |",
                      text)

    def test_two_budget_segments_each_count_for_their_own_days(self):
        day = dt.date
        found = budget.expected([(700.0, day(2026, 12, 1), day(2026, 12, 7)),
                                 (600.0, day(2026, 12, 8), day(2026, 12, 13))], WEEK)
        self.assertAlmostEqual(found["expected"], 700.0)          # one day at 100, six at 100

    def test_impression_loss(self):
        text = self.ask(FakeGoogle(), "impression-loss", "--period", "last week")[1]
        self.assertIn("| Budget | 600 | 60.0% |", text)
        self.assertIn("| Example IO A | 800 | 80.0% | Budget 75.0%; Frequency cap 25.0% |", text)
        self.assertIn("(no reason given)", text)

    def test_reach_keeps_missing_apart_from_zero_and_refuses_long_periods(self):
        text = self.ask(FakeGoogle(), "reach", "--period", "last week")[1]
        self.assertIn("| Example Launch | 12,000 | 2.50 |", text)
        self.assertIn("| Example Always-on | NA | NA |", text)
        self.assertIn("may still be incomplete", text)
        code, text = self.ask(FakeGoogle(), "reach", "--from", "2026-08-01", "--to", "2026-12-01")
        self.assertEqual(code, 2)
        self.assertIn("at most 92 days", text)

    def test_check_setup(self):
        code, text = self.ask(FakeGoogle(), "check-setup")
        self.assertEqual(code, 0)
        self.assertIn("Everything works.", text)
        code, text = self.ask(FakeGoogle(refuse=LOSS.types), "check-setup")     # though today's files are saved
        self.assertEqual(code, 1)
        self.assertIn("| impression-loss report | FAILED |", text)


class SettingUp(Case):
    def test_says_what_is_missing(self):
        self.assertIn("not connected", self.ask(None, "report", "--period", "wow")[1])
        with mock.patch.dict(os.environ, {"BOB_RESOURCE_ID": ""}):
            self.assertIn("no DV360 advertiser", self.ask(FakeGoogle(), "report", "--period", "wow")[1])

    def test_a_bad_key_is_refused_without_printing_it(self):
        file = self.folder / "key.json"
        for content in ("SECRET not json", json.dumps({"type": "authorized_user", "x": "SECRET"})):
            file.write_text(content)
            with self.assertRaises(Dv360Error) as caught:
                load_key({"DV360_SERVICE_ACCOUNT": str(file)})
            self.assertNotIn("SECRET", str(caught.exception))

    def test_periods_are_the_other_plugins_words(self):
        self.assertEqual(windows("last week"), [WEEK])
        self.assertEqual(windows("last week", vs="previous")[1], (dt.date(2026, 11, 30), dt.date(2026, 12, 6)))
        for wrong in ({"period": "2026-12-20"}, {"start": "2026-12-01"}, {}):
            with self.assertRaises(PeriodError):
                windows(**wrong)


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

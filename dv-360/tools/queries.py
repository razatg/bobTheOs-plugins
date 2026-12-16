"""Saved report queries: create each once per advertiser, run it again with new dates, download, parse.

Google keeps a query until it is deleted, and each run may carry its own dates. So one query per advertiser and
report definition serves every period. Its id is kept in the advertiser's data folder (queries.json). When that
is lost, the query is found again at Google by its title, which names the advertiser and the exact definition.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import os
import random
import time
from dataclasses import dataclass
from pathlib import Path

from .client import Dv360Error
from .helpers.dates import today
from .helpers.periods import Window

WAITS = (5, 10, 20, 40, 80)          # seconds between looks at a running report: Google's advice
GIVE_UP_AFTER = 1500                 # seconds for all of a command's reports; package.yaml's timeout is 1800

# Each column: the API's name for it, and its heading in the CSV.
DIMENSIONS = {
    "date": ("FILTER_DATE", "Date"),
    "campaign_id": ("FILTER_MEDIA_PLAN", "Campaign ID"),
    "campaign": ("FILTER_MEDIA_PLAN_NAME", "Campaign"),
    "insertion_order_id": ("FILTER_INSERTION_ORDER", "Insertion Order ID"),
    "insertion_order": ("FILTER_INSERTION_ORDER_NAME", "Insertion Order"),
    "line_item_id": ("FILTER_LINE_ITEM", "Line Item ID"),
    "line_item": ("FILTER_LINE_ITEM_NAME", "Line Item"),
    "currency": ("FILTER_ADVERTISER_CURRENCY", "Advertiser Currency"),
    "reason": ("FILTER_IMPRESSION_LOSS_REJECTION_REASON", "Impression Loss Reason"),
}
METRICS = {
    "impressions": ("METRIC_IMPRESSIONS", "Impressions"),
    "clicks": ("METRIC_CLICKS", "Clicks"),
    "spend": ("METRIC_REVENUE_ADVERTISER", "Revenue (Advertiser Currency)"),
    "conversions": ("METRIC_TOTAL_CONVERSIONS", "Total Conversions"),
    "reach": ("METRIC_UNIQUE_REACH_IMPRESSION_REACH", "Unique Reach: Impression Reach"),
    "frequency": ("METRIC_UNIQUE_REACH_AVERAGE_IMPRESSION_FREQUENCY", "Unique Reach: Average Impression Frequency"),
    "lost": ("METRIC_IMPRESSION_LOSS_TARGETED_IMPRESSIONS", "Targeted Impressions"),
}


@dataclass(frozen=True)
class Definition:
    """One report. `types`: Google's report types to try, in order, where its docs don't say which one."""
    name: str
    types: tuple[str, ...]
    dimensions: tuple[str, ...]
    metrics: tuple[str, ...]

    def params(self, advertiser: str, report_type: str) -> dict:
        return {"type": report_type, "groupBys": [DIMENSIONS[d][0] for d in self.dimensions],
                "filters": [{"type": "FILTER_ADVERTISER", "value": advertiser}],
                "metrics": [METRICS[m][0] for m in self.metrics]}

    def title(self, advertiser: str, report_type: str) -> str:
        definition = json.dumps(self.params(advertiser, report_type), sort_keys=True)
        return f"bob-dv360 | {advertiser} | {self.name} | {hashlib.sha256(definition.encode()).hexdigest()[:10]}"


DELIVERY = Definition("delivery", ("STANDARD",),
                      ("date", "campaign_id", "campaign", "insertion_order_id", "insertion_order", "line_item_id",
                       "line_item", "currency"), ("impressions", "clicks", "spend", "conversions"))
LOSS = Definition("impression-loss", ("STANDARD", "INVENTORY_AVAILABILITY"),
                  ("insertion_order_id", "insertion_order", "reason"), ("lost",))
REACH = {level: Definition(f"reach-{level}", ("REACH",), (f"{column}_id", column), ("reach", "frequency"))
         for level, column in (("campaign", "campaign"), ("insertion-order", "insertion_order"),
                               ("line-item", "line_item"))}


@dataclass
class Report:
    window: Window
    rows: list[dict]
    total: dict | None               # Google's own total row, when the file has one
    file: Path
    type: str


class Queries:
    """Reports for one advertiser, with what is remembered about them in its data folder."""

    def __init__(self, google, advertiser: str, folder: Path, sleep=time.sleep, clock=time.monotonic):
        self.google, self.advertiser, self.folder = google, advertiser, folder
        self.sleep, self.clock = sleep, clock
        self.memory = folder / "queries.json"
        self._known: list[dict] | None = None

    def fetch(self, definition: Definition, windows: list[Window], fresh: bool = False) -> list[Report]:
        """The report for each period. All are started first, then waited for, so two take about as long as one.
        `fresh`: ask Google even when today's file is there."""
        worked = self._remembered("types").get(definition.name)
        types = sorted(definition.types, key=lambda t: t != worked)      # the one that worked before, first
        problems, empty = [], None
        for report_type in types:
            try:
                found = self._fetch(definition, report_type, windows, fresh)
            except _WrongType as exc:
                problems.append(f"{report_type}: {exc}")
                continue
            if any(report.rows for report in found):
                self._remember("types", definition.name, report_type)
                return found
            empty = empty or found
            if report_type == worked:
                break
        if empty:                                 # Google made it, with nothing in it
            return empty
        raise Dv360Error(f"Google could not make the {definition.name} report. " + " ".join(problems), 400)

    def _fetch(self, definition: Definition, report_type: str, windows: list[Window], fresh: bool) -> list[Report]:
        title = definition.title(self.advertiser, report_type)
        files = [self._file(title, definition, window) for window in windows]
        running = {}
        for window, file in zip(windows, files):
            if fresh or not file.exists():
                running[file] = self._start(definition, report_type, title, window, file)
        deadline = self.clock() + GIVE_UP_AFTER
        for file, (query, report) in running.items():
            self._wait(query, report, file, deadline)
        found = []
        for window, file in zip(windows, files):
            rows, total = parse(file.read_text(encoding="utf-8-sig"), definition)
            found.append(Report(window, rows, total, file, report_type))
        return found

    # ---- one report

    def _file(self, title: str, definition: Definition, window: Window) -> Path:
        # Today's date is in the name: the same question today reuses the file; tomorrow asks Google again,
        # because DV360 can correct its numbers for up to 31 days.
        return (self.folder / "raw" /
                f"{definition.name}-{title[-10:]}-{window[0]}_{window[1]}-asof-{today()}.csv")

    def _start(self, definition: Definition, report_type: str, title: str, window: Window,
               file: Path) -> tuple[str, str]:
        waiting = self._remembered("running").get(file.name)
        if waiting:                               # an earlier run gave up waiting for this same report
            try:
                self.google.report(*waiting)
                return waiting[0], waiting[1]
            except Dv360Error as exc:
                if exc.status not in (403, 404):
                    raise
                self._remember("running", file.name, None)
        dates = {"range": "CUSTOM_DATES", "customStartDate": _date(window[0]), "customEndDate": _date(window[1])}
        query = self._remembered("queries").get(title) or self._find(title)
        if query:
            try:
                return self._started(file, query, self.google.run_query(query, dates))
            except Dv360Error as exc:
                if exc.status not in (403, 404):  # deleted, or another service account's: make a new one
                    raise
                self._remember("queries", title, None)
        try:
            query = self.google.create_query({
                "metadata": {"title": title, "dataRange": dates, "format": "CSV"},
                "params": definition.params(self.advertiser, report_type), "schedule": {"frequency": "ONE_TIME"}})
        except Dv360Error as exc:
            if exc.status == 400:
                raise _WrongType(str(exc)) from None
            raise
        self._remember("queries", title, query)
        return self._started(file, query, self.google.run_query(query, dates))

    def _find(self, title: str) -> str | None:
        """The query at Google with exactly this title (so this advertiser and this definition), if any."""
        if self._known is None:
            self._known = self.google.list_queries()
        for query in self._known:
            if (query.get("metadata") or {}).get("title") == title:
                self._remember("queries", title, str(query["queryId"]))
                return str(query["queryId"])
        return None

    def _started(self, file: Path, query: str, report: str) -> tuple[str, str]:
        self._remember("running", file.name, [query, report])
        return query, report

    def _wait(self, query: str, report: str, file: Path, deadline: float) -> None:
        for turn in range(10_000):
            metadata = self.google.report(query, report).get("metadata") or {}
            state = (metadata.get("status") or {}).get("state")
            if state == "DONE":
                content = self.google.download(metadata.get("googleCloudStoragePath", ""))
                _write(file, content)
                self._remember("running", file.name, None)
                return
            if state == "FAILED":
                self._remember("running", file.name, None)
                raise _WrongType("the report failed at Google")
            pause = WAITS[min(turn, len(WAITS) - 1)] + random.random()
            if self.clock() + pause > deadline:
                raise Dv360Error("Google is still making the report. Ask again in a few minutes: it will pick up "
                                 "the same report, not start over.")
            self.sleep(pause)

    # ---- queries.json

    def _remembered(self, part: str) -> dict:
        try:
            found = json.loads(self.memory.read_text()).get(part)
        except (OSError, ValueError, AttributeError):
            return {}
        return found if isinstance(found, dict) else {}

    def _remember(self, part: str, key: str, value) -> None:
        memory = {name: self._remembered(name) for name in ("queries", "types", "running")}
        if value is None:
            memory[part].pop(key, None)
        else:
            memory[part][key] = value
        _write(self.memory, json.dumps(memory, indent=2).encode())


class _WrongType(Exception):
    """Google will not make this report with this report type."""


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_bytes(content)
    part.replace(path)


def _date(day: dt.date) -> dict:
    return {"year": day.year, "month": day.month, "day": day.day}


# ---- Google's CSV ----------------------------------------------------------------------------------------

def parse(text: str, definition: Definition) -> tuple[list[dict], dict | None]:
    """A report's rows and Google's total row. After the table come a blank line and notes about the report."""
    lines = csv.reader(io.StringIO(text))
    header = next(lines, [])
    if not any(cell.strip() for cell in header) or "no data returned" in " ".join(header).lower():
        return [], None
    headings = {_heading(cell): i for i, cell in enumerate(header)}
    wanted = {name: _heading((DIMENSIONS | METRICS)[name][1]) for name in definition.dimensions + definition.metrics}
    missing = [(DIMENSIONS | METRICS)[name][1] for name, heading in wanted.items() if heading not in headings]
    if missing:
        raise Dv360Error(f"the {definition.name} report has no column {', '.join(missing)}; it has: "
                         f"{', '.join(header)[:400]}")
    rows, total = [], None
    for cells in lines:
        if not any(cell.strip() for cell in cells) or "no data returned" in cells[0].lower():
            break
        cells += [""] * (len(header) - len(cells))
        row = {name: cells[headings[heading]].strip() for name, heading in wanted.items()}
        for name in definition.metrics:
            row[name] = _number(row[name])
        if any(row[name] for name in definition.dimensions if name != "currency"):
            if row.get("date"):
                row["date"] = row["date"].replace("/", "-")
            rows.append(row)
        else:
            total = row
    return rows, total


def _heading(text: str) -> str:
    """Google's docs write "(Advertiser Currency)"; its files have written "(Adv Currency)"."""
    return " ".join(text.lower().replace("(adv currency)", "(advertiser currency)").split())


def _number(text: str) -> float | None:
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None                               # "-", "" or "< 1000": not a number, and not zero

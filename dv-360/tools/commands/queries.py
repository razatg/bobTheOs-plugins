"""Saved report queries: create each once per advertiser, run it again with new dates, download, read.

Google keeps a query until it is deleted, and each run may carry its own dates. So one query per advertiser and
report definition serves every period. Its id is kept in the advertiser's data folder (queries.json). When that
is lost, the query is found again at Google by its title, which names the advertiser and the exact definition.
"""

from __future__ import annotations

import csv
import io
import json
import os
import random
import time
from dataclasses import dataclass, field
from pathlib import Path

from commands.client import Dv360Error
from dv360.datasets import DIMENSIONS, METRICS, Definition
from dv360.paths import today
from dv360.periods import Period

WAITS = (5, 10, 20, 40, 80)          # seconds between looks at a running report: Google's advice
GIVE_UP_AFTER = 1500                 # seconds for all of a command's reports; package.yaml's timeout is 1800


@dataclass
class Report:
    rows: list[dict]
    total: dict | None = None        # Google's own total row, when the file has one
    tried: list[str] = field(default_factory=list)      # what each report type gave, when none gave rows


class Queries:
    """Reports for one advertiser, with what is remembered about them in its data folder."""

    def __init__(self, google, advertiser: str, folder: Path, sleep=time.sleep, clock=time.monotonic):
        self.google, self.advertiser, self.folder = google, advertiser, folder
        self.sleep, self.clock = sleep, clock
        self.deadline = clock() + GIVE_UP_AFTER
        self.memory = folder / "queries.json"
        self._known: list[dict] | None = None

    def fetch(self, definition: Definition, period: Period) -> Report:
        """The report for the period, from Google now. With no rows, `tried` says what each report type gave."""
        worked = self._remembered("types").get(definition.name)
        types = sorted(definition.types, key=lambda t: t != worked)      # the one that worked before, first
        tried, made = [], False
        for report_type in types:
            try:
                rows, total = parse(self._report(definition, report_type, period), definition)
            except _WrongType as exc:
                tried.append(f"{report_type}: {exc}")
                continue
            if rows:
                self._remember("types", definition.name, report_type)
                return Report(rows, total)
            made = True
            tried.append(f"{report_type}: empty")
        if made:
            return Report([], None, tried)
        raise Dv360Error(f"Google could not make the {definition.name} report. " + " ".join(tried), 400)

    # ---- one report

    def _report(self, definition: Definition, report_type: str, period: Period) -> str:
        title = definition.title(self.advertiser, report_type)
        run = f"{title} | {period} | {today()}"
        return self._wait(run, *self._start(definition, report_type, title, period, run))

    def _start(self, definition: Definition, report_type: str, title: str, period: Period,
               run: str) -> tuple[str, str]:
        waiting = self._remembered("running").get(run)
        if waiting:                               # an earlier run gave up waiting for this same report
            try:
                self.google.report(*waiting)
                return waiting[0], waiting[1]
            except Dv360Error as exc:
                if exc.status not in (403, 404):
                    raise
                self._remember("running", run, None)
        dates = {"range": "CUSTOM_DATES", "customStartDate": _date(period.start), "customEndDate": _date(period.end)}
        query = self._remembered("queries").get(title) or self._find(title)
        if query:
            try:
                return self._started(run, query, self.google.run_query(query, dates))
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
                raise _WrongType(f"refused. {exc}") from None
            raise
        self._remember("queries", title, query)
        return self._started(run, query, self.google.run_query(query, dates))

    def _find(self, title: str) -> str | None:
        """The query at Google with exactly this title (so this advertiser and this definition), if any."""
        if self._known is None:
            self._known = self.google.list_queries()
        for query in self._known:
            if (query.get("metadata") or {}).get("title") == title:
                self._remember("queries", title, str(query["queryId"]))
                return str(query["queryId"])
        return None

    def _started(self, run: str, query: str, report: str) -> tuple[str, str]:
        self._remember("running", run, [query, report])
        return query, report

    def _wait(self, run: str, query: str, report: str) -> str:
        for turn in range(10_000):
            metadata = self.google.report(query, report).get("metadata") or {}
            state = (metadata.get("status") or {}).get("state")
            if state == "DONE":
                content = self.google.download(metadata.get("googleCloudStoragePath", ""))
                self._remember("running", run, None)
                return content.decode("utf-8-sig")
            if state == "FAILED":
                self._remember("running", run, None)
                raise _WrongType("the report failed at Google")
            pause = WAITS[min(turn, len(WAITS) - 1)] + random.random()
            if self.clock() + pause > self.deadline:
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
        write(self.memory, json.dumps(memory, indent=2))


class _WrongType(Exception):
    """Google will not make this report with this report type."""


def write(path: Path, content: str) -> None:
    """All of it or none: a run stopped half way leaves no half file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(content, encoding="utf-8", newline="")
    part.replace(path)


def _date(day) -> dict:
    return {"year": day.year, "month": day.month, "day": day.day}


# ---- Google's CSV ----------------------------------------------------------------------------------------

def parse(text: str, definition: Definition) -> tuple[list[dict], dict | None]:
    """A report's rows and Google's total row. After the table come a blank line and notes about the report."""
    lines = csv.reader(io.StringIO(text))
    header = next(lines, [])
    if not any(cell.strip() for cell in header) or "no data returned" in " ".join(header).lower():
        return [], None
    headings = {_heading(cell): i for i, cell in enumerate(header)}
    wanted = {name: _heading((DIMENSIONS | METRICS)[name][1]) for name in definition.columns}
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
            if row.get("hour"):
                row["hour"] = int(row["hour"])
            rows.append(row)
        else:
            total = row
    return rows, total


def _heading(text: str) -> str:
    """Google's docs write "(Advertiser Currency)"; its files write "(Adv Currency)"."""
    return " ".join(text.lower().replace("(adv currency)", "(advertiser currency)").split())


def _number(text: str) -> float | None:
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None                               # "-", "" or "< 1000": not a number, and not zero

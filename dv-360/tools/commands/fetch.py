"""`fetch`: pull DV360 data into the advertiser's data folder (pulls/<dataset>/).

    fetch --all                                            every dataset: only when the question needs them all
    fetch --query youtube_hourly --days 7
    fetch --query reach_campaign_period --from 2026-12-07 --to 2026-12-13
    fetch --report io_daily.json --days 14                 the agent's own report (report.py)

What was pulled today is current and not pulled again; --again is for when the person says the numbers changed. An older pull is: DV360 corrects its numbers for up to 31
days. An empty pull never counts as pulled.
"""

from __future__ import annotations

import csv
import datetime as dt
import io

from commands import entities
from commands.client import Dv360Error
from commands.queries import Queries, Report, write
from commands.report import own_report
from dv360.data import pulls, read
from dv360.datasets import BUDGET_COLUMNS, BUDGETS, NO_LOSS_DATA, datasets, definition
from dv360.paths import now, pulls_dir, today
from dv360.periods import DAY, Period, day

EVERYTHING = (("delivery_daily", 62), (BUDGETS, 0))      # 62 days: this month so far, and the same days before it


def wanted(args) -> list[tuple[str, Period]]:
    if args.all:
        return [(dataset, _period(dataset, "", args.end, days)) for dataset, days in EVERYTHING]
    name = own_report(args.report) if getattr(args, "report", "") else args.query
    if name not in datasets():
        raise ValueError(f"name a dataset with --query, define your own with --report, or use --all; there are: "
                         f"{', '.join(datasets())}")
    return [(name, _period(name, args.start, args.end, args.days))]


def _period(dataset: str, start: str, end: str, days: int) -> Period:
    if dataset == BUDGETS:
        return day(today())
    last = _day(end) if end else today() - DAY
    first = _day(start) if start else last - DAY * ((days or definition(dataset).usual) - 1)
    if last > today():
        raise ValueError(f"--to {last} is after today")
    period, most = Period(first, last), definition(dataset).most
    if most and len(period.days) > most:
        raise ValueError(f"{dataset} covers at most {most} days; {period} is {len(period.days)}")
    return period


def _day(text: str) -> dt.date:
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{text!r} is not a date; use YYYY-MM-DD") from None


def pull(queries: Queries, dataset: str, period: Period, again: bool = False) -> str:
    """Pull one dataset for a period, and say in one line what came."""
    what = "budgets, status and types as they are now" if dataset == BUDGETS else str(period)
    if not again:
        for found in pulls(dataset):
            if (found.start, found.end, found.at.date()) == (period.start, period.end, today()) \
                    and len(read(found.path)):
                return f"{dataset}, {what}: current (pulled today at {found.at:%H:%M})"
    if dataset == BUDGETS:
        rows, columns = entities.budgets(queries.google, queries.advertiser), BUDGET_COLUMNS
    else:
        report_of = definition(dataset)
        report = queries.fetch(report_of, period)
        _check(dataset, period, report)
        rows, columns = report.rows, report_of.columns
    _save(dataset, queries.advertiser, period, rows, columns)
    if rows:
        return f"{dataset}, {what}: {len(rows)} rows"
    if dataset == BUDGETS:
        return f"{dataset}, {what}: DV360 lists no insertion orders or line items"
    said = f"{dataset}, {what}: Google returned no rows ({'; '.join(report.tried)})."
    return f"{said} {NO_LOSS_DATA}." if dataset == "impression_loss_period" else said


def _check(dataset: str, period: Period, report: Report) -> None:
    """The rows against Google's own total, and one currency only: a wrong file is never saved."""
    currencies = sorted({row["currency"] for row in report.rows if row.get("currency")})
    if len(currencies) > 1:
        raise Dv360Error(f"{dataset} mixes currencies ({', '.join(currencies)}), which can't be added up")
    for metric in ("impressions", "spend"):
        theirs = (report.total or {}).get(metric)
        if theirs is None:
            continue
        ours = sum(row[metric] or 0 for row in report.rows)
        if abs(ours - theirs) > max(1.0, 0.001 * theirs):
            raise Dv360Error(f"{dataset} for {period} was not saved: its {metric} add up to {ours:,.2f}, but "
                             f"Google's total is {theirs:,.2f}")


def _save(dataset: str, advertiser: str, period: Period, rows: list[dict], columns: tuple[str, ...]) -> None:
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: "" if v is None else v for k, v in row.items()} for row in rows)
    write(pulls_dir() / dataset / f"{advertiser}_{period.start}_{period.end}_{now():%Y%m%dT%H%M%S}.csv",
          text.getvalue())

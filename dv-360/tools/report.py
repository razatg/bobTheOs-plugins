"""`report`: delivery metrics for a period, and what changed against another one."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from .client import Dv360Error
from .helpers.dates import today
from .helpers.periods import Window, days, label
from .queries import DELIVERY, Queries, Report
from .tables import amount, change, chosen, per, percent, save, shown, table

SUMS = ("impressions", "clicks", "spend", "conversions")
LEVELS = {"campaign": "campaign", "insertion-order": "insertion_order", "line-item": "line_item"}
HEADS = {"campaign": "campaign", "insertion-order": "insertion order", "line-item": "line item"}


def run(queries: Queries, windows: list[Window], level: str, by: str, campaign: str, top: int, out: Path) -> str:
    reports = queries.fetch(DELIVERY, windows)
    notes = [note for report in reports for note in check(report)]
    periods = [only(report.rows, campaign) for report in reports]
    if not any(periods):
        return (f"No delivery in DV360 for {' or '.join(label(w) for w in windows)}"
                + (f" for campaign '{campaign}'" if campaign else "") + ".")
    unit = currency(periods[0] + periods[-1])
    entities = [grouped(rows, level) for rows in periods]
    files = [save(out / f"report-{level}-{w[0]}_{w[1]}.csv", [with_rates(r) for r in found.values()],
                  _columns(level)) for w, found in zip(windows, entities)]
    lines = [f"# DV360 delivery: {label(windows[0])}" + (f" against {label(windows[1])}" if len(windows) > 1 else ""),
             f"Spend is DV360's Revenue in the advertiser's currency ({unit}).", "", *_totals(periods, windows), ""]
    if by == "day":
        lines += _days(periods[0])
        files.append(save(out / f"report-day-{windows[0][0]}_{windows[0][1]}.csv",
                          [with_rates(r) for r in grouped(periods[0], "date").values()], _columns("date")))
    else:
        lines += _entities(entities, level, top)
    if len(windows) > 1 and days(windows[0]) != days(windows[1]):
        notes.append(f"The periods differ in length ({days(windows[0])} and {days(windows[1])} days): compare rates, "
                     "not totals.")
    if windows[0][1] >= today() - dt.timedelta(days=1):
        notes.append("The latest day may still rise: Google updates delivery every few hours.")
    return "\n".join(lines + [""] + [f"- {note}" for note in notes] + [f"- File: {file}" for file in files])


# ---- arithmetic: shared with budget ------------------------------------------------------------------------

def only(rows: list[dict], campaign: str) -> list[dict]:
    return [row for row in rows if chosen(campaign, row["campaign_id"], row["campaign"])]


def add(rows: list[dict]) -> dict:
    return {metric: sum(row[metric] or 0.0 for row in rows) for metric in SUMS}


def grouped(rows: list[dict], level: str) -> dict[str, dict]:
    """Rows added up per entity (by id: names repeat) or per date, with the names above it."""
    key = "date" if level == "date" else f"{LEVELS[level]}_id"
    found: dict[str, dict] = {}
    for row in rows:
        entry = found.setdefault(row[key], {**{c: row[c] for c in _names(level)}, **dict.fromkeys(SUMS, 0.0)})
        for metric in SUMS:
            entry[metric] += row[metric] or 0.0
    return found


def with_rates(values: dict) -> dict:
    """Rates from totals, never averaged."""
    return {**values, "ctr_percent": per(values["clicks"], values["impressions"], 100),
            "cpm": per(values["spend"], values["impressions"], 1000), "cpc": per(values["spend"], values["clicks"]),
            "cost_per_conversion": per(values["spend"], values["conversions"])}


def currency(rows: list[dict]) -> str:
    found = sorted({row["currency"] for row in rows if row["currency"]})
    if len(found) > 1:
        raise Dv360Error(f"the report mixes currencies ({', '.join(found)}); they can't be added up")
    return found[0] if found else "currency not given"


def check(report: Report) -> list[str]:
    """The rows against Google's own total row."""
    if not report.rows:
        return []
    if not report.total:
        return [f"{label(report.window)}: the file has no total row, so the sum wasn't checked."]
    ours, problems = add(report.rows), []
    for metric in ("impressions", "spend"):
        theirs = report.total[metric]
        if theirs is not None and abs(ours[metric] - theirs) > max(1.0, 0.001 * theirs):
            problems.append(f"CHECK FAILED, {label(report.window)}: {metric} rows add up to "
                            f"{amount(ours[metric], 2)}, Google's total is {amount(theirs, 2)}.")
    return problems


# ---- tables ------------------------------------------------------------------------------------------------

def _names(level: str) -> list[str]:
    if level == "date":
        return ["date"]
    order = list(LEVELS)
    return [c for name in order[:order.index(level) + 1] for c in (f"{LEVELS[name]}_id", LEVELS[name])]


def _columns(level: str) -> list[str]:
    return _names(level) + list(SUMS) + ["ctr_percent", "cpm", "cpc", "cost_per_conversion"]


def _totals(periods: list[list[dict]], windows: list[Window]) -> list[str]:
    values = [with_rates(add(rows)) for rows in periods]
    places = {"impressions": 0, "clicks": 0, "conversions": 0}
    rows = []
    for metric in (*SUMS, "ctr_percent", "cpm", "cpc", "cost_per_conversion"):
        cells = [amount(v[metric], places.get(metric, 2)) for v in values]
        rows.append([metric, *cells] + ([change(values[0][metric], values[1][metric])] if len(values) > 1 else []))
    lines = table(["total", *(label(w) for w in windows)] + (["change"] if len(values) > 1 else []), rows)
    if len(values) > 1 and values[1]["impressions"] and values[0]["impressions"]:
        old, new = (v["spend"] / v["impressions"] for v in reversed(values))
        volume = (values[0]["impressions"] - values[1]["impressions"]) * old
        price = values[0]["impressions"] * (new - old)
        lines += ["", f"Spend changed by {values[0]['spend'] - values[1]['spend']:+,.2f}: {volume:+,.2f} from the "
                      f"number of impressions, {price:+,.2f} from CPM."]
    return lines


def _entities(found: list[dict[str, dict]], level: str, top: int) -> list[str]:
    now, before = found[0], found[1] if len(found) > 1 else None
    blank = dict.fromkeys(SUMS, 0.0)
    every = {**(before or {}), **now}

    def size(key: str) -> float:                  # with a comparison, what moved most comes first
        spend = now.get(key, blank)["spend"]
        return abs(spend - before.get(key, blank)["spend"]) if before is not None else spend

    keys = sorted(every, key=size, reverse=True)
    rows = []
    for key in keys[:top]:
        a = with_rates(now.get(key, blank))
        row = [every[key][LEVELS[level]] or key, amount(a["impressions"]), amount(a["clicks"]),
               percent(a["ctr_percent"]), amount(a["spend"], 2), amount(a["cpm"], 2), amount(a["conversions"])]
        if before is not None:
            b = before.get(key, blank)["spend"]
            row += [amount(b, 2), f"{a['spend'] - b:+,.2f}", change(a["spend"], b)]
        rows.append(row)
    head = [HEADS[level], "impressions", "clicks", "CTR", "spend", "CPM", "conversions"]
    if before is not None:
        head += ["spend before", "spend change", "change"]
    return table(head, rows) + shown(len(keys), top)


def _days(rows: list[dict]) -> list[str]:
    body = []
    for day, values in sorted(grouped(rows, "date").items()):
        v = with_rates(values)
        body.append([day, amount(v["impressions"]), amount(v["clicks"]), percent(v["ctr_percent"]),
                     amount(v["spend"], 2), amount(v["cpm"], 2), amount(v["conversions"])])
    return table(["date", "impressions", "clicks", "CTR", "spend", "CPM", "conversions"], body)

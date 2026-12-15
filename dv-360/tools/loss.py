"""`impression-loss`: the impressions insertion orders lost, by Google's rejection reason."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from .helpers.dates import today
from .helpers.periods import Window, label
from .queries import LOSS, Queries
from .tables import amount, chosen, per, percent, save, shown, table

HISTORY = 30                         # days of Inventory Availability data Google keeps
MAIN_REASONS = 3


def run(queries: Queries, window: Window, name: str, top: int, out: Path) -> str:
    report = queries.fetch(LOSS, [window])[0]
    rows = [{**row, "reason": row["reason"] or "(no reason given)", "lost": row["lost"] or 0.0}
            for row in report.rows if chosen(name, row["insertion_order_id"], row["insertion_order"])]
    old = window[0] < today() - dt.timedelta(days=HISTORY)
    age = f"Google may keep only the last {HISTORY} days of this data, so an older period can be empty or cut short."
    if not rows:
        return f"DV360 reports no impression loss for {label(window)}." + (f" {age}" if old else "")
    reasons = _add(rows, "reason")
    total = sum(reasons.values())
    for row in rows:
        row["share_percent"] = per(row["lost"], total, 100)
    file = save(out / f"impression-loss-{window[0]}_{window[1]}.csv", rows,
                ["insertion_order_id", "insertion_order", "reason", "lost", "share_percent"])
    lines = [f"# DV360 impression loss: {label(window)}",
             "Counts are Google's \"Targeted Impressions\" for each rejection reason. Shares are of the total "
             "reported here, not of every impression that was available.", "",
             *table(["reason", "impressions", "share"],
                    [[r, amount(n), percent(per(n, total, 100))] for r, n in _largest(reasons)]
                    + [["total", amount(total), "100.0%" if total else "NA"]]), ""]
    orders = _add(rows, "insertion_order_id")
    names = {row["insertion_order_id"]: row["insertion_order"] for row in rows}
    body = []
    for order, lost in _largest(orders)[:top]:
        main = _largest(_add([r for r in rows if r["insertion_order_id"] == order], "reason"))[:MAIN_REASONS]
        body.append([names[order] or order, amount(lost), percent(per(lost, total, 100)),
                     "; ".join(f"{reason} {percent(per(n, lost, 100))}" for reason, n in main)])
    lines += table(["insertion order", "impressions", "share", "main reasons"], body) + shown(len(orders), top)
    return "\n".join(lines + [""] + ([f"- {age}"] if old else []) + [f"- File: {file}"])


def _add(rows: list[dict], key: str) -> dict[str, float]:
    found: dict[str, float] = {}
    for row in rows:
        found[row[key]] = found.get(row[key], 0.0) + row["lost"]
    return found


def _largest(found: dict[str, float]) -> list[tuple[str, float]]:
    return sorted(found.items(), key=lambda item: item[1], reverse=True)

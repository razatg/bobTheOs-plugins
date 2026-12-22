"""Budgets against delivery: what each budget should have spent by now, spread evenly over its own dates.

    pacing(periods.month_to_date(), "insertion_order")

Budgets come from DV360 itself, so one that spent nothing still shows: it is the one most behind.
"""

from __future__ import annotations

import datetime as dt

from .data import latest, load
from .periods import Period, as_period

LEVELS = ("campaign", "insertion_order", "line_item")
KEEP = ("campaign_id", "campaign", "insertion_order_id", "insertion_order", "line_item_id", "line_item")


def pacing(period, level: str = "insertion_order"):
    """One row per budget (or per campaign and unit): expected, actual, difference (actual - expected) and
    pacing_percent, beside all it delivered. `unit` says what they count: the currency, or impressions."""
    import pandas as pd

    if level not in LEVELS:
        raise ValueError(f"level is one of {', '.join(LEVELS)}, not {level!r}")
    period, own = as_period(period), "line_item" if level == "line_item" else "insertion_order"
    delivery, budgets = load("delivery_daily", period), latest("budgets")
    key, names = f"{own}_id", list(KEEP[:KEEP.index(own) + 1])
    spent = delivery.groupby(key, as_index=False).agg({**{c: "last" for c in names if c != key},
                                                       "spend": "sum", "impressions": "sum"})
    left = {row[key]: row for row in spent.to_dict("records")}
    rows = []
    for identity, parts in budgets[budgets["level"] == own].groupby(key, sort=False):
        parts = parts.to_dict("records")
        plan, actual = expected(parts, period), left.pop(identity, None)
        if plan["expected"] is None and actual is None:
            continue
        rows.append(_compare({**{c: parts[0][c] for c in (*names, "status", "pacing_type", "unit")}, **plan},
                             actual or {}))
    for actual in left.values():                  # delivered, but DV360 no longer lists it
        rows.append(_compare({**{c: actual[c] for c in names}, "status": "", "pacing_type": "", "unit": "",
                              "expected": None, "note": "not found in DV360 (deleted?)"}, actual))
    if level == "campaign":
        rows, names = _campaigns(rows), names[:2]
    table = pd.DataFrame(rows, columns=[*names, "status", "pacing_type", "unit", "budget", "budget_start",
                                        "budget_end", "expected", "actual", "difference", "pacing_percent", "spend",
                                        "impressions", "note"])
    order = table["difference"].astype(float).abs().sort_values(ascending=False, na_position="last").index
    return table.loc[order].reset_index(drop=True)


def expected(parts: list[dict], period: Period) -> dict:
    """Each budget's even share for the days it has in the period. None when no budget covers any of them."""
    dated = [(float(p["budget"]), _day(p["budget_start"]), _day(p["budget_end"])) for p in parts
             if p["budget"] and p["budget"] > 0 and p["budget_start"] and p["budget_end"]]
    used = [(money, start, end) for money, start, end in dated
            if start <= end and start <= period.end and end >= period.start]
    note = next((p["note"] for p in parts if p["note"]), "")
    if not used:
        return {"expected": None, "note": note or "no budget on these dates"}
    share = sum(money * ((min(end, period.end) - max(start, period.start)).days + 1) / ((end - start).days + 1)
                for money, start, end in used)
    return {"expected": share, "budget": sum(money for money, _, _ in used), "note": note,
            "budget_start": str(min(s for _, s, _ in used)), "budget_end": str(max(e for _, _, e in used))}


def _compare(row: dict, actual: dict) -> dict:
    spend, impressions = actual.get("spend", 0.0), actual.get("impressions", 0.0)
    counted = impressions if row["unit"] == "impressions" else spend
    return {**row, "spend": spend, "impressions": impressions, "actual": counted, **_against(counted, row["expected"])}


def _against(actual: float, planned: float | None) -> dict:
    return {"difference": None if planned is None else actual - planned,
            "pacing_percent": actual / planned * 100 if planned else None}


def _campaigns(rows: list[dict]) -> list[dict]:
    """Insertion orders added up per campaign and unit. What was delivered without a budget is kept out of the
    pacing, and said in the note."""
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        groups.setdefault((row["campaign_id"], row["unit"] == "impressions"), []).append(row)
    found = []
    for members in groups.values():
        planned = [r for r in members if r["expected"] is not None]
        want = sum(r["expected"] for r in planned) if planned else None
        actual = sum(r["actual"] for r in planned or members)
        loose = sum(r["actual"] for r in members if r["expected"] is None) if planned else 0
        kinds = {r["pacing_type"] for r in planned}
        found.append({**{c: members[0][c] for c in ("campaign_id", "campaign")}, "status": "",
                      "unit": next((r["unit"] for r in members if r["unit"]), ""),
                      "pacing_type": kinds.pop() if len(kinds) == 1 else "mixed" if kinds else "",
                      "budget": sum(r["budget"] for r in planned) if planned else None, "expected": want,
                      "actual": actual, **_against(actual, want), "spend": sum(r["spend"] for r in members),
                      "impressions": sum(r["impressions"] for r in members),
                      "note": f"{loose:,.2f} more delivered without a budget" if loose else
                              "" if planned else "no budget on these dates"})
    return found


def _day(text: str) -> dt.date:
    return dt.date.fromisoformat(text)

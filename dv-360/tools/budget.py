"""`budget`: what each budget should have spent by now, spread evenly over its dates, against what it did spend.

Budgets come from DV360 itself, not the delivery report: an insertion order that spent nothing is missing from a
delivery report, and it is the one most behind.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from .helpers.periods import Window, days, label
from .queries import DELIVERY, Queries
from .report import HEADS, LEVELS, check, currency, grouped, only
from .tables import amount, chosen, per, percent, save, shown, table

MICROS = 1_000_000
IMPRESSIONS = "BUDGET_UNIT_IMPRESSIONS"
FIELDS = ["campaign_id", "campaign", "insertion_order_id", "insertion_order", "line_item_id", "line_item", "status",
          "pacing", "unit", "budget_start", "budget_end", "budget", "expected", "actual", "difference",
          "pacing_percent", "note"]


def run(queries: Queries, window: Window, level: str, campaign: str, top: int, out: Path) -> str:
    google, advertiser = queries.google, queries.advertiser
    report = queries.fetch(DELIVERY, [window])[0]
    names = {str(c["campaignId"]): c.get("displayName", "") for c in google.campaigns(advertiser)}
    orders = google.insertion_orders(advertiser)
    unit = ((google.advertiser(advertiser).get("generalConfig") or {}).get("currencyCode")
            or currency(report.rows))
    spent = grouped(only(report.rows, campaign), "line-item" if level == "line-item" else "insertion-order")
    if level == "line-item":
        orders_by_id = {str(o["insertionOrderId"]): o for o in orders}
        rows = [line_item_row(item, orders_by_id.get(str(item.get("insertionOrderId")), {}), names, window)
                for item in google.line_items(advertiser)]
    else:
        rows = [insertion_order_row(order, names, window) for order in orders]
    rows = [row for row in rows if chosen(campaign, row["campaign_id"], row["campaign"])]
    rows = settle(rows, spent, LEVELS["line-item" if level == "line-item" else "insertion-order"] + "_id", unit)
    detail = save(out / f"budget-{'line-item' if level == 'line-item' else 'insertion-order'}-"
                        f"{window[0]}_{window[1]}.csv", rows, FIELDS)
    if not rows:
        return f"No budgets and no spend in DV360 for {label(window)}" + (f" for campaign '{campaign}'." if campaign
                                                                          else ".")
    lines = [f"# DV360 budget against actual: {label(window)} ({days(window)} days)",
             "Expected = each budget spread evenly over its own dates, for the days in this period. "
             "Difference = actual − expected: negative is underspent, positive is overspent.", ""]
    lines += _total(rows, unit)
    if level == "campaign":
        rows = by_campaign(rows)
    lines += _table(rows, level, top)
    notes = check(report)
    if any(row["unit"] == "impressions" for row in rows):
        notes.append("Budgets set in impressions are compared with impressions served, and kept out of the money "
                     "total.")
    if any(row["pacing"] in ("ahead", "asap") for row in rows):
        notes.append("'ahead' and 'asap' are set to spend faster than evenly: being over expected early on is "
                     "normal for them.")
    return "\n".join(lines + [""] + [f"- {note}" for note in notes] + [f"- File: {detail}"])


# ---- budgets ------------------------------------------------------------------------------------------------

def insertion_order_row(order: dict, names: dict[str, str], window: Window) -> dict:
    budget = order.get("budget") or {}
    parts = [(int(s.get("budgetAmountMicros") or 0) / MICROS, *_dates(s.get("dateRange")))
             for s in budget.get("budgetSegments") or []]
    return {**_who(order, names), "insertion_order_id": str(order["insertionOrderId"]),
            "insertion_order": order.get("displayName", ""), "unit": _unit(budget), **expected(parts, window)}


def line_item_row(item: dict, order: dict, names: dict[str, str], window: Window) -> dict:
    budget = item.get("budget") or {}
    kind = str(budget.get("budgetAllocationType", "")).removeprefix("LINE_ITEM_BUDGET_ALLOCATION_TYPE_")
    row = {**_who(item, names), "insertion_order_id": str(item.get("insertionOrderId", "")),
           "insertion_order": order.get("displayName", ""), "line_item_id": str(item["lineItemId"]),
           "line_item": item.get("displayName", ""), "unit": _unit(budget)}
    if kind != "FIXED":
        return {**row, "expected": None, "note": {"UNLIMITED": "no budget of its own (unlimited)",
                "AUTOMATIC": "DV360 sets its budget automatically"}.get(kind, "no fixed budget")}
    scale = 1 if budget.get("budgetUnit") == IMPRESSIONS else MICROS     # Google: impressions are a plain count
    part = (int(budget.get("maxAmount") or 0) / scale, *_dates((item.get("flight") or {}).get("dateRange")))
    return {**row, **expected([part], window)}


def expected(parts: list[tuple[float, dt.date | None, dt.date | None]], window: Window) -> dict:
    """Each budget's even share for the days it has in the period. None when no budget covers any of them."""
    used = [(money, start, end) for money, start, end in parts
            if money > 0 and start and end and start <= end and start <= window[1] and end >= window[0]]
    if not used:
        undated = any(money > 0 and not (start and end) for money, start, end in parts)
        return {"expected": None, "note": "its budget has no dates" if undated else "no budget on these dates"}
    return {"expected": sum(money / days((start, end)) * days((max(start, window[0]), min(end, window[1])))
                            for money, start, end in used),
            "budget": sum(money for money, _, _ in used), "budget_start": min(s for _, s, _ in used),
            "budget_end": max(e for _, _, e in used)}


def settle(rows: list[dict], spent: dict[str, dict], key: str, unit: str) -> list[dict]:
    """Put the actuals beside the budgets. Keeps whatever had a budget or delivery in the period."""
    left, found = dict(spent), []
    for row in rows:
        actual = left.pop(row[key], None)
        if row["expected"] is None and not actual:
            continue
        found.append(_compare(row, actual or {}, unit))
    for actual in left.values():                  # delivered, but DV360 no longer lists it
        names = {k: v for k, v in actual.items() if k in FIELDS}
        found.append(_compare({**names, "status": "", "pacing": "", "unit": "currency", "expected": None,
                               "note": "not found in DV360 (deleted?)"}, actual, unit))
    return sorted(found, key=lambda r: abs(r["difference"] or 0), reverse=True)


def _compare(row: dict, actual: dict, unit: str) -> dict:
    counted = actual.get("impressions" if row["unit"] == "impressions" else "spend", 0.0)
    planned = row["expected"]
    return {**row, "unit": "impressions" if row["unit"] == "impressions" else unit, "actual": counted,
            "difference": None if planned is None else counted - planned,
            "pacing_percent": per(counted, planned, 100)}


def by_campaign(rows: list[dict]) -> list[dict]:
    """Insertion orders added up per campaign and unit. Only those with a budget: spend without one is noted."""
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        groups.setdefault((row["campaign_id"], row["unit"]), []).append(row)
    found = []
    for (_, unit), members in groups.items():
        planned = [r for r in members if r["expected"] is not None]
        loose = sum(r["actual"] for r in members if r["expected"] is None)
        want = sum(r["expected"] for r in planned) if planned else None
        actual = sum(r["actual"] for r in planned) if planned else loose
        pace = {r["pacing"] for r in planned}
        note = "no budget on these dates" if not planned else f"{amount(loose, 2)} more spent without a budget" \
            if loose else ""
        found.append({"campaign": members[0]["campaign"] or members[0]["campaign_id"], "unit": unit, "status": "",
                      "pacing": pace.pop() if len(pace) == 1 else "mixed" if pace else "", "expected": want,
                      "actual": actual, "difference": None if want is None else actual - want,
                      "pacing_percent": per(actual, want, 100), "note": note})
    return sorted(found, key=lambda r: abs(r["difference"] or 0), reverse=True)


def _who(entity: dict, names: dict[str, str]) -> dict:
    campaign = str(entity.get("campaignId", ""))
    return {"campaign_id": campaign, "campaign": names.get(campaign, ""),
            "status": str(entity.get("entityStatus", "")).removeprefix("ENTITY_STATUS_").lower(),
            "pacing": str((entity.get("pacing") or {}).get("pacingType", "")).removeprefix("PACING_TYPE_").lower()}


def _unit(budget: dict) -> str:
    return "impressions" if budget.get("budgetUnit") == IMPRESSIONS else "currency"


def _dates(found: dict | None) -> tuple[dt.date | None, dt.date | None]:
    def day(part: dict | None) -> dt.date | None:
        try:
            return dt.date(part["year"], part["month"], part["day"])
        except (KeyError, TypeError, ValueError):
            return None
    return day((found or {}).get("startDate")), day((found or {}).get("endDate"))


# ---- tables -------------------------------------------------------------------------------------------------

def _total(rows: list[dict], unit: str) -> list[str]:
    money = [r for r in rows if r["unit"] == unit]
    planned = [r for r in money if r["expected"] is not None]
    loose = sum(r["actual"] for r in money if r["expected"] is None)
    if not planned:
        return []
    want, actual = sum(r["expected"] for r in planned), sum(r["actual"] for r in planned)
    under = sum(min(r["difference"], 0) for r in planned)
    over = sum(max(r["difference"], 0) for r in planned)
    lines = table(["total with a budget", unit], [
        ["expected", amount(want, 2)], ["actual", amount(actual, 2)], ["difference", f"{actual - want:+,.2f}"],
        ["pacing", percent(per(actual, want, 100))], ["underspent, added up", amount(under, 2)],
        ["overspent, added up", amount(over, 2)]])
    return lines + (["", f"Besides that, {amount(loose, 2)} {unit} was spent where there is no budget to compare with."]
                    if loose else []) + [""]


def _table(rows: list[dict], level: str, top: int) -> list[str]:
    body = []
    for r in rows[:top]:
        name = r.get(LEVELS[level]) or r.get(f"{LEVELS[level]}_id") or "unnamed"
        difference = "NA" if r["difference"] is None else f"{r['difference']:+,.2f}"
        body.append([name, r["status"], r["pacing"], r["unit"], amount(r["expected"], 2), amount(r["actual"], 2),
                     difference, percent(r["pacing_percent"]), r.get("note", "")])
    return table([HEADS[level], "status", "pacing type", "unit", "expected", "actual", "difference", "pacing",
                  "note"], body) + shown(len(rows), top)

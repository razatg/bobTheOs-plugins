"""The `budgets` dataset: insertion orders and line items from the DV360 API, one row per budget.

An insertion order has a row for each of its budget segments; one with no budget has a row that says so.
"""

from __future__ import annotations

import datetime as dt

MICROS = 1_000_000
IMPRESSIONS = "BUDGET_UNIT_IMPRESSIONS"
WHY = {"UNLIMITED": "no budget of its own (unlimited)", "AUTOMATIC": "DV360 sets its budget automatically"}


def budgets(google, advertiser: str) -> list[dict]:
    currency = (google.advertiser(advertiser).get("generalConfig") or {}).get("currencyCode") or "currency not given"
    campaigns = {str(c["campaignId"]): c.get("displayName", "") for c in google.campaigns(advertiser)}
    orders = {str(o["insertionOrderId"]): o for o in google.insertion_orders(advertiser)}
    rows = []
    for order in orders.values():
        who = _who(order, campaigns, orders, currency) | {"level": "insertion_order"}
        rows += [who | part for part in _segments(order.get("budget") or {})]
    for item in google.line_items(advertiser):
        rows.append(_who(item, campaigns, orders, currency) | _line_item_budget(item) | {
            "level": "line_item", "line_item_id": str(item["lineItemId"]), "line_item": item.get("displayName", ""),
            "line_item_type": _short(item.get("lineItemType"), "LINE_ITEM_TYPE_")})
    return rows


def _who(entity: dict, campaigns: dict[str, str], orders: dict[str, dict], currency: str) -> dict:
    campaign, order = str(entity.get("campaignId", "")), str(entity.get("insertionOrderId", ""))
    unit = (entity.get("budget") or {}).get("budgetUnit")
    return {"campaign_id": campaign, "campaign": campaigns.get(campaign, ""), "insertion_order_id": order,
            "insertion_order": orders.get(order, {}).get("displayName", ""),
            "status": _short(entity.get("entityStatus"), "ENTITY_STATUS_"),
            "pacing_type": _short((entity.get("pacing") or {}).get("pacingType"), "PACING_TYPE_"),
            "unit": "impressions" if unit == IMPRESSIONS else currency}


def _segments(budget: dict) -> list[dict]:
    parts = [_part(int(s.get("budgetAmountMicros") or 0) / MICROS, s.get("dateRange"))
             for s in budget.get("budgetSegments") or []]
    return parts or [{"note": "no budget"}]


def _line_item_budget(item: dict) -> dict:
    budget = item.get("budget") or {}
    kind = str(budget.get("budgetAllocationType", "")).removeprefix("LINE_ITEM_BUDGET_ALLOCATION_TYPE_")
    if kind != "FIXED":
        return {"note": WHY.get(kind, "no fixed budget")}
    scale = 1 if budget.get("budgetUnit") == IMPRESSIONS else MICROS     # Google: impressions are a plain count
    return _part(int(budget.get("maxAmount") or 0) / scale, (item.get("flight") or {}).get("dateRange"))


def _part(money: float, dates: dict | None) -> dict:
    start, end = _day((dates or {}).get("startDate")), _day((dates or {}).get("endDate"))
    return {"budget": money, "budget_start": start, "budget_end": end,
            "note": "" if start and end else "its budget has no dates"}


def _day(part: dict | None) -> str:
    try:
        return str(dt.date(part["year"], part["month"], part["day"]))
    except (KeyError, TypeError, ValueError):
        return ""


def _short(value, prefix: str) -> str:
    return str(value or "").removeprefix(prefix).lower()

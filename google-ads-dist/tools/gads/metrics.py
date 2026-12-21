"""Metrics, always worked out from totals: add up cost, clicks, installs and conversions first, then divide.
Never average daily or per-campaign ratios.

    totals(frame, by="campaign_name")    sums of every additive column, plus every ratio, one row per campaign
    cpa(frame, by="campaign_name")       cost, goal_conversions and cpa per campaign
    add_ratios(table, suffix="_before")  ratio columns from a table's own totals (e.g. cost_before ...)

goal_conversions is the account's primary goal: in-app conversions or installs (its setting). CPA divides by it.
"""

from __future__ import annotations

from .account import primary_goal

ADDITIVE = ("in_app_conversions", "all_conversions", "goal_conversions", "primary_conversions", "impressions",
            "conversions", "installs", "clicks", "cost")
# ratio: (numerator, denominator, scale)
RATIOS = {
    "cpa": ("cost", "goal_conversions", 1),
    "cpi": ("cost", "installs", 1),
    "cpc": ("cost", "clicks", 1),
    "cpm": ("cost", "impressions", 1000),
    "ctr_percent": ("clicks", "impressions", 100),
    "cti_percent": ("installs", "clicks", 100),
    "conversion_rate_percent": ("goal_conversions", "clicks", 100),
}


def with_goal(frame):
    """The frame with goal_conversions: the account's primary goal column."""
    goal = primary_goal()
    if "goal_conversions" not in frame.columns and goal in frame.columns:
        frame = frame.assign(goal_conversions=frame[goal])
    return frame


def totals(frame, by=None):
    """Sums of the additive columns (per `by`, a column or a list), then every ratio they allow."""
    frame = with_goal(frame)
    columns = [column for column in ADDITIVE if column in frame.columns]
    if by is None:
        summed = frame[columns].sum().to_frame().T
    else:
        keys = [by] if isinstance(by, str) else list(by)
        summed = frame.groupby(keys, dropna=False, as_index=False)[columns].sum()
    return add_ratios(summed)


def add_ratios(table, suffix: str = ""):
    """Every ratio whose two totals the table has (with the same suffix, e.g. cost_before / clicks_before)."""
    ratios = {}
    for name, (top, bottom, scale) in RATIOS.items():
        numerator, denominator = f"{top}{suffix}", f"{bottom}{suffix}"
        if numerator in table.columns and denominator in table.columns:
            ratios[f"{name}{suffix}"] = divide(table[numerator], table[denominator]) * scale
    return table.assign(**ratios)


def divide(top, bottom):
    """top / bottom, with nothing (NaN) where bottom is 0."""
    return top / bottom.where(bottom != 0)


def _only(frame, by, ratio):
    top, bottom, _ = RATIOS[ratio]
    table = totals(frame, by)
    keys = [] if by is None else ([by] if isinstance(by, str) else list(by))
    return table[[*keys, top, bottom, ratio]]


def cpa(frame, by=None):
    return _only(frame, by, "cpa")


def cpi(frame, by=None):
    return _only(frame, by, "cpi")


def cpc(frame, by=None):
    return _only(frame, by, "cpc")


def ctr(frame, by=None):
    return _only(frame, by, "ctr_percent")

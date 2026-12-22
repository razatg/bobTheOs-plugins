"""Metrics, always worked out from totals: add up first, then divide. Never average a rate over days or rows.

    totals(frame, by="campaign")         sums of every metric that adds up, and every rate, one row per campaign
    add_ratios(table, suffix="_before")  the rates of a table's own totals (spend_before / impressions_before ...)

Reach and frequency don't add up, so totals() leaves them out.
"""

from __future__ import annotations

ADDITIVE = ("impressions", "clicks", "spend", "conversions", "views", "lost")
# rate: (numerator, denominator, scale)
RATIOS = {
    "ctr_percent": ("clicks", "impressions", 100),
    "cpm": ("spend", "impressions", 1000),
    "cpc": ("spend", "clicks", 1),
    "cpv": ("spend", "views", 1),
    "cost_per_conversion": ("spend", "conversions", 1),
    "pacing_percent": ("actual", "expected", 100),
}


def totals(frame, by=None):
    """Sums of the metrics that add up (per `by`, a column or a list), then every rate they allow."""
    columns = [column for column in ADDITIVE if column in frame.columns]
    if by is None:
        return add_ratios(frame[columns].sum().to_frame().T)
    keys = [by] if isinstance(by, str) else list(by)
    return add_ratios(frame.groupby(keys, dropna=False, as_index=False)[columns].sum())


def add_ratios(table, suffix: str = ""):
    """Every rate whose two totals the table has (with the same suffix)."""
    return table.assign(**{f"{name}{suffix}": divide(table[f"{top}{suffix}"], table[f"{bottom}{suffix}"]) * scale
                           for name, (top, bottom, scale) in RATIOS.items()
                           if {f"{top}{suffix}", f"{bottom}{suffix}"} <= set(table.columns)})


def divide(top, bottom):
    """top / bottom, with nothing (NaN) where bottom is 0."""
    return top / bottom.where(bottom != 0)

"""Meta's measures as reports.yaml lists them: which add up, which never do (reach, frequency), and each ratio's
numerator and denominator. Ratios are always worked out from totals, never averaged."""

from __future__ import annotations

from pathlib import Path

import yaml

SPEC = yaml.safe_load((Path(__file__).resolve().parents[1] / "reports.yaml").read_text())
SUMMED: tuple[str, ...] = tuple(SPEC["summed"])
NOT_SUMMED: tuple[str, ...] = tuple(SPEC["not_summed"])
RATIOS: dict[str, tuple[str, str, float]] = {name: (top, bottom, float(scale))
                                              for name, (top, bottom, scale) in SPEC["derived"].items()}


def totals(frame, by=None):
    """Sums of the measures that add up (per `by`, a column or a list), then every ratio they allow. Reach and
    frequency are left out: people can't be added up across rows."""
    summed = [column for column in SUMMED if column in frame.columns]
    if by is None:
        import pandas as pd

        table = pd.DataFrame([frame[summed].sum()])
    else:
        table = frame.groupby(by, as_index=False, dropna=False)[summed].sum()
    return add_ratios(table)


def add_ratios(table, suffix: str = ""):
    """Every ratio whose two totals the table has (with the same suffix: amount_spent_before ...)."""
    table = table.copy()
    for name, (top, bottom, scale) in RATIOS.items():
        numerator, denominator = f"{top}{suffix}", f"{bottom}{suffix}"
        if numerator in table.columns and denominator in table.columns:
            table[f"{name}{suffix}"] = (table[numerator] / table[denominator].where(table[denominator] != 0)) * scale
    return table

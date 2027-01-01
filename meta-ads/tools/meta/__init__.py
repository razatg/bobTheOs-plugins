"""What a script reads Meta numbers with: the reports `report` saved, and output() that checks a table first.

    from meta import reports, load, totals, output

    output(reports(), "Saved reports")                       what is saved: level, breakdown, by, dates, file
    week = load("meta-report-adset-day-2026-12-07_2026-12-13.csv")
    output(totals(week, by=["campaign_name"]), "By campaign")
"""

from .data import LoadError, load, reports
from .measures import NOT_SUMMED, RATIOS, SUMMED, add_ratios, totals
from .output import output

__all__ = ["LoadError", "NOT_SUMMED", "RATIOS", "SUMMED", "add_ratios", "load", "output", "reports", "totals"]

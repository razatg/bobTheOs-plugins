"""What can be pulled: each dataset, its columns, and Google's names for them."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

# Each column: the API's name for it, and its heading in Google's file.
DIMENSIONS = {
    "date": ("FILTER_DATE", "Date"),
    "hour": ("FILTER_TIME_OF_DAY", "Time of Day"),
    "campaign_id": ("FILTER_MEDIA_PLAN", "Campaign ID"),
    "campaign": ("FILTER_MEDIA_PLAN_NAME", "Campaign"),
    "insertion_order_id": ("FILTER_INSERTION_ORDER", "Insertion Order ID"),
    "insertion_order": ("FILTER_INSERTION_ORDER_NAME", "Insertion Order"),
    "line_item_id": ("FILTER_LINE_ITEM", "Line Item ID"),
    "line_item": ("FILTER_LINE_ITEM_NAME", "Line Item"),
    "currency": ("FILTER_ADVERTISER_CURRENCY", "Advertiser Currency"),
    "reason": ("FILTER_IMPRESSION_LOSS_REJECTION_REASON", "Impression Loss Reason"),
}
METRICS = {
    "impressions": ("METRIC_IMPRESSIONS", "Impressions"),
    "clicks": ("METRIC_CLICKS", "Clicks"),
    "spend": ("METRIC_REVENUE_ADVERTISER", "Revenue (Advertiser Currency)"),
    "conversions": ("METRIC_TOTAL_CONVERSIONS", "Total Conversions"),
    "views": ("METRIC_TRUEVIEW_VIEWS", "TrueView: Views"),
    "reach": ("METRIC_UNIQUE_REACH_IMPRESSION_REACH", "Unique Reach: Impression Reach"),
    "frequency": ("METRIC_UNIQUE_REACH_AVERAGE_IMPRESSION_FREQUENCY", "Unique Reach: Average Impression Frequency"),
    "lost": ("METRIC_IMPRESSION_LOSS_TARGETED_IMPRESSIONS", "Targeted Impressions"),
}
BUDGETS = "budgets"                  # from the DV360 API, as it is now; not a report
BUDGET_COLUMNS = ("level", "campaign_id", "campaign", "insertion_order_id", "insertion_order", "line_item_id",
                  "line_item", "line_item_type", "status", "pacing_type", "unit", "budget", "budget_start",
                  "budget_end", "note")
NUMBERS = {*METRICS, "budget", "hour"}


@dataclass(frozen=True)
class Definition:
    """One report. `types`: Google's report types to try, in order, where its docs don't say which one.
    `usual`: the days pulled when none are given. `most`: the longest period allowed."""
    name: str
    types: tuple[str, ...]
    dimensions: tuple[str, ...]
    metrics: tuple[str, ...]
    usual: int = 7
    most: int = 0

    @property
    def columns(self) -> tuple[str, ...]:
        return self.dimensions + self.metrics

    @property
    def daily(self) -> bool:
        return "date" in self.dimensions

    def params(self, advertiser: str, report_type: str) -> dict:
        return {"type": report_type, "groupBys": [DIMENSIONS[d][0] for d in self.dimensions],
                "filters": [{"type": "FILTER_ADVERTISER", "value": advertiser}],
                "metrics": [METRICS[m][0] for m in self.metrics]}

    def title(self, advertiser: str, report_type: str) -> str:
        """Its saved query's title at Google. A changed name or definition makes a new saved query there."""
        definition = json.dumps(self.params(advertiser, report_type), sort_keys=True)
        return f"bob-dv360 | {advertiser} | {self.name} | {hashlib.sha256(definition.encode()).hexdigest()[:10]}"


REPORTS = {
    "delivery_daily": Definition("delivery", ("STANDARD",),
                                 ("date", "campaign_id", "campaign", "insertion_order_id", "insertion_order",
                                  "line_item_id", "line_item", "currency"),
                                 ("impressions", "clicks", "spend", "conversions"), usual=28),
    # Google refuses impression share beside the hour, so this one has delivery only.
    "youtube_hourly": Definition("youtube-hourly", ("YOUTUBE",),
                                 ("line_item_id", "line_item", "date", "hour", "currency"),
                                 ("impressions", "views", "spend"), most=31),
    "impression_loss_period": Definition("impression-loss", ("STANDARD", "INVENTORY_AVAILABILITY"),
                                         ("insertion_order_id", "insertion_order", "reason"), ("lost",)),
    **{f"reach_{level}_period": Definition(f"reach-{level.replace('_', '-')}", ("REACH",), (f"{level}_id", level),
                                           ("reach", "frequency"), most=92)     # Google shows none for longer
       for level in ("campaign", "insertion_order", "line_item")},
}
DATASETS = (*REPORTS, BUDGETS)
REPORT_FILE = "report.json"   # in pulls/<name>/: a report the agent defined for this advertiser (fetch --report)
NO_LOSS_DATA = ("Google returned an empty impression loss report. That is not 'no loss'. Google gives YouTube & "
                "partners line items' loss reasons only on the DV360 screen (the insertion order's Impressions lost "
                "chart), not in reports")


def datasets() -> tuple[str, ...]:
    """The plugin's datasets, and the reports the agent defined for this advertiser (fetch --report)."""
    from . import guard
    from .paths import pulls_dir

    with guard.allowed():
        own = sorted(path.parent.name for path in pulls_dir().glob(f"*/{REPORT_FILE}"))
    return (*DATASETS, *(name for name in own if name not in DATASETS))


def definition(dataset: str) -> Definition:
    """A dataset's report: one of the plugin's, or one the agent defined."""
    return REPORTS[dataset] if dataset in REPORTS else own_definition(dataset)


def own_definition(dataset: str) -> Definition:
    from . import guard
    from .paths import pulls_dir

    with guard.allowed():
        given = json.loads((pulls_dir() / dataset / REPORT_FILE).read_text())
    return Definition(dataset.replace("_", "-"), (given["type"],), tuple(given["dimensions"]), tuple(given["metrics"]),
                      usual=7, most=92)

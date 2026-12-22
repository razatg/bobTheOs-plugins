"""`check-setup`: try each thing the plugin needs with Google now, never from a saved file, and say what to fix.
It prints the service account's email (DV360 access is given to it), never the key."""

from __future__ import annotations

from commands.client import Dv360Error
from commands.queries import Queries
from dv360.datasets import NO_LOSS_DATA, REPORTS
from dv360.periods import last_days

TRIED = ("delivery_daily", "youtube_hourly", "impression_loss_period", "reach_campaign_period")


def run(queries: Queries) -> tuple[str, bool]:
    google, advertiser = queries.google, queries.advertiser
    rows, notes = [("service account key", "ok", google.email)], []

    def attempt(what: str, do) -> None:
        try:
            rows.append((what, *do()))
        except Dv360Error as exc:
            rows.append((what, "FAILED", str(exc)))

    def account():
        found = google.advertiser(advertiser)
        general = found.get("generalConfig") or {}
        return "ok", f"{found.get('displayName', '')}, {general.get('currencyCode', '?')}, {general.get('timeZone', '?')}"

    def report(dataset: str):
        found = queries.fetch(REPORTS[dataset], last_days(7))
        if found.rows:
            return "ok", f"{len(found.rows)} rows for the last 7 days"
        if dataset == "impression_loss_period":
            notes.append(f"{NO_LOSS_DATA}.")
        return "empty", f"no rows for the last 7 days ({'; '.join(found.tried)})"

    attempt(f"advertiser {advertiser}", account)
    attempt("budgets", lambda: ("ok", f"{len(google.insertion_orders(advertiser))} insertion orders"))
    for dataset in TRIED:
        attempt(dataset, lambda dataset=dataset: report(dataset))
    good = all(row[1] != "FAILED" for row in rows)
    notes.append("Everything answers." if good else "Fix the FAILED lines, then run check-setup again.")
    lines = ["| check | result | details |", "|---|---|---|"]
    lines += ["| " + " | ".join(str(cell).replace("|", "/").replace("\n", " ") for cell in row) + " |" for row in rows]
    return "\n".join(["# DV360 setup", "", *lines, "", *notes]), good

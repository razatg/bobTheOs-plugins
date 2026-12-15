"""`check-setup`: try each thing the plugin needs with Google now, never from a saved file, and say what to fix.
It prints the service account's email (DV360 access is given to it), never the key."""

from __future__ import annotations

import datetime as dt

from .client import Dv360Error
from .helpers.dates import today
from .queries import DELIVERY, LOSS, REACH, Queries
from .tables import table


def run(queries: Queries) -> tuple[str, bool]:
    google, advertiser = queries.google, queries.advertiser
    yesterday = today() - dt.timedelta(days=1)
    week = (yesterday - dt.timedelta(days=6), yesterday)
    rows = [["service account key", "ok", google.email]]

    def attempt(what: str, do) -> None:
        try:
            rows.append([what, "ok", do()])
        except Dv360Error as exc:
            rows.append([what, "FAILED", str(exc)])

    def account() -> str:
        found = google.advertiser(advertiser)
        general = found.get("generalConfig") or {}
        return f"{found.get('displayName', '')}, {general.get('currencyCode', '?')}, {general.get('timeZone', '?')}"

    def report(definition) -> str:
        found = queries.fetch(definition, [week], fresh=True)[0]
        return f"{len(found.rows)} rows for the last 7 days (report type {found.type})"

    attempt(f"advertiser {advertiser}", account)
    attempt("budgets", lambda: f"{len(google.insertion_orders(advertiser))} insertion orders")
    for definition in (DELIVERY, LOSS, REACH["campaign"]):
        attempt(f"{definition.name} report", lambda definition=definition: report(definition))
    good = all(row[1] == "ok" for row in rows)
    end = "Everything works." if good else "Fix the FAILED lines, then run check-setup again."
    return "\n".join(["# DV360 setup", "", *table(["check", "result", "details"], rows), "", end]), good

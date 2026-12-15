"""The only file that talks to Google: the service account's sign-in, and the reading calls the plugin makes.

Two APIs: Bid Manager v2 (reports) and Display & Video 360 v4 (names, budgets). The only thing it creates is a
saved report query of the service account's own; it changes nothing in an advertiser.
"""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from google.auth.exceptions import GoogleAuthError
from google.oauth2 import service_account
from googleapiclient import discovery
from googleapiclient.errors import HttpError

SCOPES = ["https://www.googleapis.com/auth/doubleclickbidmanager",   # reports
          "https://www.googleapis.com/auth/display-video"]           # budgets; Google has no read-only version
KEY_VARIABLE = "DV360_SERVICE_ACCOUNT"
REPORT_HOST = "storage.googleapis.com"
RETRIES = 4                          # reading calls only: rate limits and server errors, with growing waits
EVERY_STATUS = " OR ".join(f'entityStatus="ENTITY_STATUS_{s}"' for s in ("ACTIVE", "PAUSED", "ARCHIVED"))


class Dv360Error(Exception):
    """A problem to tell the person in plain words. `status` is Google's HTTP status, when it answered."""

    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


def load_key(environment=os.environ) -> dict:
    path = environment.get(KEY_VARIABLE, "").strip()
    if not path:
        raise Dv360Error("dv-360 is not connected for this client: the Admin enters the service account's JSON key "
                         f"({KEY_VARIABLE}) on the client's PLUGINS tab")
    try:
        key = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        raise Dv360Error("the service account key cannot be read as JSON: the Admin should enter the whole key file "
                         "again") from None
    if not isinstance(key, dict) or key.get("type") != "service_account" or not key.get("client_email"):
        raise Dv360Error("the key entered is not a service account key (its type should be service_account)")
    return key


class Google:
    """The calls the plugin makes. Tests give `http` (a fake transport) or a stand-in for the whole class."""

    def __init__(self, key: dict | None = None, http=None):
        self.email = (key or {}).get("client_email", "")
        options = {"cache_discovery": False, "static_discovery": True}
        if http is not None:
            options["http"] = http
        else:
            try:
                options["credentials"] = service_account.Credentials.from_service_account_info(key, scopes=SCOPES)
            except (ValueError, GoogleAuthError):
                raise Dv360Error("the service account key is incomplete: the Admin should enter it again") from None
        self.reports = discovery.build("doubleclickbidmanager", "v2", **options)
        self.display = discovery.build("displayvideo", "v4", **options)

    # ---- Bid Manager: saved queries and their reports

    def list_queries(self) -> list[dict]:
        return self._pages(lambda token: self.reports.queries().list(pageSize=100, pageToken=token), "queries")

    def create_query(self, body: dict) -> str:
        return str(self._do(self.reports.queries().create(body=body), retries=0)["queryId"])

    def run_query(self, query_id: str, data_range: dict) -> str:
        request = self.reports.queries().run(queryId=query_id, body={"dataRange": data_range})
        return str(self._do(request, retries=0)["key"]["reportId"])

    def report(self, query_id: str, report_id: str) -> dict:
        return self._do(self.reports.queries().reports().get(queryId=query_id, reportId=report_id))

    def download(self, url: str) -> bytes:
        place = urlparse(url)
        if place.scheme != "https" or place.hostname != REPORT_HOST:
            raise Dv360Error(f"Google gave a report link outside {REPORT_HOST}; not downloading it")
        try:
            with urllib.request.urlopen(url, timeout=120) as answer:
                return answer.read()
        except OSError as exc:                    # never the link itself: it is signed
            raise Dv360Error(f"the finished report could not be downloaded ({type(exc).__name__})") from None

    # ---- Display & Video 360: the advertiser, its campaigns, insertion orders and line items

    def advertiser(self, advertiser: str) -> dict:
        return self._do(self.display.advertisers().get(advertiserId=advertiser))

    def campaigns(self, advertiser: str) -> list[dict]:
        return self._entities(self.display.advertisers().campaigns(), advertiser, "campaigns", 200)

    def insertion_orders(self, advertiser: str) -> list[dict]:
        return self._entities(self.display.advertisers().insertionOrders(), advertiser, "insertionOrders", 100)

    def line_items(self, advertiser: str) -> list[dict]:
        return self._entities(self.display.advertisers().lineItems(), advertiser, "lineItems", 200)

    def _entities(self, resource, advertiser: str, key: str, size: int) -> list[dict]:
        # Without the status filter Google leaves archived ones out, though they may have spent in the period.
        return self._pages(lambda token: resource.list(advertiserId=advertiser, pageSize=size, pageToken=token,
                                                       filter=f"({EVERY_STATUS})"), key)

    # ---- how a call is made

    def _pages(self, request, key: str) -> list[dict]:
        found, token = [], None
        while True:
            page = self._do(request(token))
            found += page.get(key, [])
            token = page.get("nextPageToken")
            if not token:
                return found

    def _do(self, request, retries: int = RETRIES) -> dict:
        try:
            return request.execute(num_retries=retries)
        except HttpError as exc:
            raise Dv360Error(self._explain(int(exc.resp.status), str(exc.reason or "").strip()),
                             int(exc.resp.status)) from None
        except GoogleAuthError as exc:
            raise Dv360Error("Google did not accept the service account key (deleted, disabled or mistyped?): "
                             f"{str(exc)[:200]}") from None
        except OSError as exc:
            raise Dv360Error(f"Google could not be reached ({type(exc).__name__})") from None

    def _explain(self, status: int, reason: str) -> str:
        said = f" Google said: {reason[:300]}" if reason else ""
        if status in (401, 403):
            return (f"Google refused access ({status}). Check that both APIs are enabled in the key's Google Cloud "
                    f"project and that {self.email or 'the service account'} has access to this advertiser in "
                    f"DV360.{said}")
        if status == 404:
            return f"Google found nothing there, or the service account cannot see it (404).{said}"
        if status == 429:
            return f"Google's request limit is reached (429); try again later.{said}"
        return f"Google answered with an error ({status}).{said}"

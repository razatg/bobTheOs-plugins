"""The Google Ads account this run is for, as Bob hands it: BOB_RESOURCE_ID, BOB_RESOURCE_NAME, BOB_SETTINGS and
BOB_GOALS. Bob picks the account (the chat's, or the one named with --resource)."""

from __future__ import annotations

import json
import os

GOALS = ("in_app_conversions", "installs")


class AccountError(Exception):
    """No Google Ads account in this run."""


def customer_id() -> str:
    account = os.environ.get("BOB_RESOURCE_ID", "").replace("-", "")
    if not account:
        raise AccountError("No Google Ads account in this chat. Your Admin adds Google Ads accounts on the client's "
                           "PLUGINS → google-ads-dist page.")
    return account


def name() -> str:
    return os.environ.get("BOB_RESOURCE_NAME") or customer_id()


def settings() -> dict:
    return json.loads(os.environ.get("BOB_SETTINGS") or "{}")


def goals() -> dict:
    return json.loads(os.environ.get("BOB_GOALS") or "{}")


def primary_goal() -> str:
    """The conversion this account counts: in_app_conversions or installs (the account's setting)."""
    goal = str(settings().get("primary_goal") or "in_app_conversions")
    return goal if goal in GOALS else "in_app_conversions"


def profile() -> dict:
    """Settings and goals together, as the apply checks read them."""
    from apply.goals import with_goal_aliases

    return with_goal_aliases({**settings(), "goals": goals(), "account_name": name(),
                              "google_ads_customer_id": customer_id()})

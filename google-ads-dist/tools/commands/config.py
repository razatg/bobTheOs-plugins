"""`check-config`: is this account ready? Says what is set, never a key's value."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from gads import account
from gads.data import inventory

from .errors import die


def check_config(args) -> None:
    try:
        customer = account.customer_id()
    except account.AccountError as exc:
        die(str(exc))
    settings = account.settings()
    print(f"Account: {account.name()} ({customer})")
    manager = re.sub(r"\D", "", str(settings.get("mcc_id") or ""))
    print(f"Manager account: {'set' if manager else 'none'}"
          + (" (same as the account: leave it empty unless the account is a manager)" if manager == customer else ""))
    print(f"Primary goal: {account.primary_goal()}; currency: {settings.get('currency') or 'not set'}")
    sign_in = os.environ.get("BOB_SIGN_IN_FILE", "")
    fields = json.loads(Path(sign_in).read_text()) if sign_in and Path(sign_in).is_file() else {}
    missing = [key for key in ("developer_token", "client_id", "client_secret", "refresh_token") if not fields.get(key)]
    print("Your Google sign-in: " + ("ready" if not missing else
          ("missing " + ", ".join(missing)) if fields else "not in this run (pulling needs it)"))
    pulled = inventory()
    print(f"Pulled: {len(pulled)} pulls of {pulled['query'].nunique() if len(pulled) else 0} queries")
    print("Changes go live with bob_make_live, with each person's own Google sign-in.")

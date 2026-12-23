"""`fetch`: pull Google Ads data into the account's data folder (raw/<query>/), with the person's own sign-in.

    fetch --query campaign_daily --from 2026-12-01 --to 2026-12-14
    fetch --query campaign_network_period --from 2026-12-07 --to 2026-12-13   (a whole-period query: those dates)
    fetch --all                                                               (what most questions need)

A daily query is pulled in pieces of at most 7 days, so one pull never makes a burst of rows. A window already
pulled is pulled again only with --again (newer data wins when read). The datasets of the account as it is now
(gads.data.CURRENT) and change_history are pulled again unless pulled today after the last change Bob made live.
"""

from __future__ import annotations

import atexit
import csv
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .errors import die
from gads import account
from gads.data import CURRENT, datasets, pulls
from gads.paths import QUERIES, changed_at, raw_dir, today

PIECE_DAYS = 7
NOW = (*CURRENT, "change_history")   # the account as it is now: pulled again unless pulled today
EVERYTHING = (("campaign_daily", 28), ("network_daily", 28), ("conversion_action_daily", 28),
              ("bid_budget_inputs", 7), ("change_history", 14))
SIGN_IN_FIELDS = ("developer_token", "client_id", "client_secret", "refresh_token")
UNREACHABLE = ("could not contact dns servers", "hostname lookup error", "temporary failure in name resolution",
               "name or service not known", "nodename nor servname", "failed to connect")
REFUSED = ("unauthenticated", "permission_denied", "invalid_grant", "user_permission_denied")


def fetch(args) -> None:
    if os.environ.get("BOB_ALLOW_FETCH", "1") == "0":
        die("pulling from Google Ads is off here; use the data already pulled")
    wanted = [(name, args.days or days) for name, days in EVERYTHING] if args.all else [(args.query, args.days)]
    if not args.all and not args.query:
        die("name a query with --query (or use --all); queries: " + ", ".join(datasets()))
    config = _config()
    for query, days in wanted:
        if query not in datasets():
            die(f"no query {query!r}; there are: {', '.join(datasets())}")
        start, end = _range(args, days)
        for piece_start, piece_end in _pieces(query, start, end):
            _pull(query, piece_start, piece_end, config, again=args.again)


def _range(args, days: int | None) -> tuple[dt.date, dt.date]:
    end = dt.date.fromisoformat(args.to) if args.to else today() - dt.timedelta(days=1)
    start = dt.date.fromisoformat(args.from_date) if args.from_date else end - dt.timedelta(days=(days or 7) - 1)
    if start > end:
        die(f"--from {start} is after --to {end}")
    return start, end


def _pieces(query: str, start: dt.date, end: dt.date) -> list[tuple[dt.date, dt.date]]:
    if not query.endswith("_daily"):
        return [(start, end)]
    pieces, cursor = [], start
    while cursor <= end:
        piece_end = min(cursor + dt.timedelta(days=PIECE_DAYS - 1), end)
        pieces.append((cursor, piece_end))
        cursor = piece_end + dt.timedelta(days=1)
    return pieces


def _pull(query: str, start: dt.date, end: dt.date, config: str, *, again: bool) -> None:
    same = [pull for pull in pulls(query) if pull.start == start and pull.end == end]
    changed = changed_at()
    fresh = [pull for pull in same if pull.pulled_at.date() >= today() and not (changed and pull.pulled_at < changed)]
    if (fresh if query in NOW else same) and not again:
        print(f"{query} {start}..{end}: already pulled ({same[0].pulled_at:%Y-%m-%d %H:%M}); --again pulls it anew")
        return
    folder = raw_dir() / query
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{account.customer_id()}_{start}_{end}_{_run_id(folder)}.csv"
    with tempfile.TemporaryDirectory(prefix="google-ads-dist-") as tmp:
        query_file = Path(tmp) / f"{query}.sql"
        query_file.write_text(_render(query, start, end))
        result = subprocess.run(_garf(query_file, Path(tmp) / "out", config), text=True, capture_output=True)
        if result.returncode != 0:
            _failed(query, f"{result.stdout}\n{result.stderr}")
        produced = sorted((Path(tmp) / "out").glob("*.csv"))
        if not produced:
            die(f"Google Ads returned nothing for {query} {start}..{end}")
        shutil.move(str(produced[0]), target)
    with target.open(newline="") as file:
        rows = max(sum(1 for _ in csv.reader(file)) - 1, 0)
    print(f"{query} {start}..{end}: {rows} rows")


def _render(query: str, start: dt.date, end: dt.date) -> str:
    values = {"start_date": start.isoformat(), "end_date": end.isoformat(), "period_start": start.isoformat(),
              "period_end": end.isoformat(), "yesterday": (today() - dt.timedelta(days=1)).isoformat(),
              "sdlw": (today() - dt.timedelta(days=8)).isoformat(),
              "min_impressions": int(account.settings().get("creative_min_impressions") or 50000)}
    return (QUERIES / f"{query}.sql").read_text().format(**values)


def _garf(query_file: Path, out: Path, config: str) -> list[str]:
    own = Path(sys.executable).parent / "garf"   # the plugin's own environment
    garf = str(own) if own.exists() else (shutil.which("garf") or "garf")
    return [garf, str(query_file), "--source", "google-ads", "--output", "csv", f"--csv.destination-folder={out}",
            f"--source.account={account.customer_id()}", f"--source.path-to-config={config}"]


def _config() -> str:
    """A Google Ads config for this run from the person's own sign-in (BOB_SIGN_IN_FILE), through the client's
    manager account if it has one. Written where only this run reads it, and gone after."""
    sign_in = os.environ.get("BOB_SIGN_IN_FILE", "")
    if not sign_in:
        die("pulling from Google Ads needs your own Google sign-in: sign in to google-ads-dist under PLUGINS in "
            "Bob's panel, then ask again", error_code="SIGN_IN_REQUIRED")
    values = json.loads(Path(sign_in).read_text())
    config = {key: str(values[key]) for key in SIGN_IN_FIELDS if values.get(key)}
    manager = re.sub(r"\D", "", str(account.settings().get("mcc_id") or ""))
    if manager:
        config["login_customer_id"] = manager
    handle, path = tempfile.mkstemp(prefix="google-ads-", suffix=".yaml")
    with os.fdopen(handle, "w") as file:
        file.write("".join(f"{key}: {json.dumps(value)}\n" for key, value in config.items()) + "use_proto_plus: true\n")
    atexit.register(lambda: Path(path).unlink(missing_ok=True))
    return path


def _failed(query: str, output: str) -> None:
    text = output.lower()
    if any(pattern in text for pattern in UNREACHABLE):
        die("Bob can't reach Google Ads from here (googleads.googleapis.com); try again later")
    if any(pattern in text for pattern in REFUSED):
        die("Google refused your sign-in for this account: sign in to google-ads-dist again under PLUGINS in Bob's "
            "panel, and check you can open this account in Google Ads", error_code="SIGN_IN_REQUIRED")
    tail = "\n".join(line for line in output.strip().splitlines()[-6:])
    die(f"Google Ads could not run {query}:\n{tail}")


def _run_id(folder: Path) -> str:
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    taken = {path.name for path in folder.glob(f"*_{stamp}*")}
    return stamp if not taken else f"{stamp}-{len(taken):03d}"

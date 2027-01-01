"""`fetch`: pull Google Ads data into the account's data folder (raw/<query>/), with the person's own sign-in.

    fetch --query campaign_daily --from 2026-12-01 --to 2026-12-14
    fetch --query campaign_network_period --from 2026-12-07 --to 2026-12-13   (a whole-period query: those dates)
    fetch --all                                                               (every dataset: only when needed)
    fetch --gaql low_text.sql --from 2026-12-17 --to 2026-12-30               (the agent's own query: gaql.py)

A daily query is pulled in pieces of at most 7 days, so one pull never makes a burst of rows. A window already
pulled is current and not pulled again; --again is for when the person says the numbers changed (newer data wins
when read). The datasets of the account as it is now (gads.data.CURRENT) and change_history have no period: one
pulled today after the last change Bob made live is current whatever the dates, and --again does not pull it.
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
from .gaql import ROW_LIMIT, limited, own_query
from gads import account
from gads.data import CURRENT, datasets, pulls
from gads.paths import QUERIES, changed_at, query_file, raw_dir, today

PIECE_DAYS = 7
NOW = (*CURRENT, "change_history")   # the account as it is now: pulled again unless pulled today
EVERYTHING = (("campaign_daily", 28), ("network_daily", 28), ("conversion_action_daily", 28),
              ("bid_budget_inputs", 7), ("change_history", 14))
SIGN_IN_FIELDS = ("developer_token", "client_id", "client_secret", "refresh_token")
UNREACHABLE = ("could not contact dns servers", "hostname lookup error", "temporary failure in name resolution",
               "name or service not known", "nodename nor servname", "failed to connect")
LOG_LINE = re.compile(r"\]\[(INFO|DEBUG)\]")   # garf's progress lines, not what went wrong
REFUSED = ("unauthenticated", "permission_denied", "invalid_grant", "user_permission_denied")


def fetch(args) -> None:
    if os.environ.get("BOB_ALLOW_FETCH", "1") == "0":
        die("pulling from Google Ads is off here; use the data already pulled")
    wanted = _wanted(args)
    config = _config()
    for query, days in wanted:
        start, end = _range(args, days)
        for piece_start, piece_end in _pieces(query, start, end):
            _pull(query, piece_start, piece_end, config, again=args.again)


def _wanted(args) -> list[tuple[str, int | None]]:
    if getattr(args, "gaql", None):
        return [(own_query(args.gaql), args.days)]
    if args.all:
        return [(name, args.days or days) for name, days in EVERYTHING]
    if not args.query:
        die("name a query with --query, write your own with --gaql, or use --all; queries: " + ", ".join(datasets()))
    if args.query not in datasets():
        die(f"no query {args.query!r}; there are: {', '.join(datasets())}")
    return [(args.query, args.days)]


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


def _current(query: str, start: dt.date, end: dt.date) -> list:
    """Pulls that still hold: the same window, or for the account as it is now, any pulled today after the last
    change Bob made live (its dates mean nothing)."""
    if query not in NOW:
        return [pull for pull in pulls(query) if pull.start == start and pull.end == end]
    changed = changed_at()
    return [pull for pull in pulls(query) if pull.pulled_at.date() >= today() and not (changed and pull.pulled_at < changed)]


def _pull(query: str, start: dt.date, end: dt.date, config: str, *, again: bool) -> None:
    current = _current(query, start, end)
    if current and (query in NOW or not again):
        when = f"{current[0].pulled_at:%Y-%m-%d %H:%M}"
        if query in NOW:
            note = ": --again pulls it only after a change goes live, or tomorrow" if again else ""
            print(f"{query}: current (pulled {when}; nothing made live since){note}")
        else:
            print(f"{query} {start}..{end}: current (pulled {when})")
        return
    folder = raw_dir() / query
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{account.customer_id()}_{start}_{end}_{_run_id(folder)}.csv"
    with tempfile.TemporaryDirectory(prefix="google-ads-dist-") as tmp:
        query_file = Path(tmp) / f"{query}.sql"
        query_file.write_text(_render(query, start, end))
        result = subprocess.run(_garf(query_file, Path(tmp) / "out", config), text=True, capture_output=True)
        if result.returncode != 0:
            _failed(query, f"{result.stdout}\n{result.stderr}", result.returncode)
        produced = sorted((Path(tmp) / "out").glob("*.csv"))
        if not produced:
            die(f"Google Ads returned nothing for {query} {start}..{end}")
        shutil.move(str(produced[0]), target)
    print(f"{query} {start}..{end}: {_rows(query, target, f'{start}..{end}')} rows")


def _rows(query: str, target: Path, window: str) -> int:
    """How many rows the pull kept. The agent's own query keeps none past its limit (gaql.ROW_LIMIT)."""
    with target.open(newline="") as file:
        rows = max(sum(1 for _ in csv.reader(file)) - 1, 0)
    if rows > ROW_LIMIT and not (QUERIES / f"{query}.sql").exists():
        target.unlink()
        die(f"{query} {window} has more than {ROW_LIMIT:,} rows, so nothing was kept: ask for less (fewer columns, a "
            "WHERE filter, fewer days)")
    return rows


def _render(query: str, start: dt.date, end: dt.date) -> str:
    values = {"start_date": start.isoformat(), "end_date": end.isoformat(), "period_start": start.isoformat(),
              "period_end": end.isoformat(), "yesterday": (today() - dt.timedelta(days=1)).isoformat(),
              "sdlw": (today() - dt.timedelta(days=8)).isoformat(),
              "min_impressions": int(account.settings().get("creative_min_impressions") or 50000)}
    text = query_file(query).read_text()
    return (text if (QUERIES / f"{query}.sql").exists() else limited(text)).format(**values)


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


def _failed(query: str, output: str, code: int = 1) -> None:
    text = output.lower()
    if any(pattern in text for pattern in UNREACHABLE):
        die("Bob can't reach Google Ads from here (googleads.googleapis.com); try again later")
    if any(pattern in text for pattern in REFUSED):
        die("Google refused your sign-in for this account: sign in to google-ads-dist again under PLUGINS in Bob's "
            "panel, and check you can open this account in Google Ads", error_code="SIGN_IN_REQUIRED")
    if code < 0:
        die(f"Google Ads query {query} was stopped before it finished (signal {-code}), most often because it ran out "
            "of memory: ask for less (fewer columns or days, a WHERE filter with --gaql, or a shorter --from/--to)")
    said = [line for line in output.strip().splitlines() if line.strip() and not LOG_LINE.search(line)]
    die(f"Google Ads could not run {query}:\n" + ("\n".join(said[-8:]) or "(it gave no reason)"))


def _run_id(folder: Path) -> str:
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    taken = {path.name for path in folder.glob(f"*_{stamp}*")}
    return stamp if not taken else f"{stamp}-{len(taken):03d}"

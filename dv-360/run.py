"""The plugin's one entry point: `python run.py <command> [--option value ...]` (package.yaml commands)."""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from tools import budget, loss, reach, report, setup
from tools.client import Dv360Error, Google, load_key
from tools.helpers.errors import CommandError
from tools.helpers.periods import PeriodError, windows
from tools.queries import Queries


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run.py")
    commands = parser.add_subparsers(dest="command", required=True)
    levels = ["campaign", "insertion-order", "line-item"]

    def command(name: str, about: str, level: str = "") -> argparse.ArgumentParser:
        made = commands.add_parser(name, help=about)
        made.add_argument("--period", default="", help="a Bob period: 'last week', 'yesterday', 'wow', 'mtd', a date")
        made.add_argument("--from", dest="start", default="", help="YYYY-MM-DD (with --to), instead of --period")
        made.add_argument("--to", dest="end", default="", help="YYYY-MM-DD, the last day")
        made.add_argument("--top", type=int, default=20, help="how many rows to print")
        if level:
            made.add_argument("--level", choices=levels, default=level, help="what each row is")
        return made

    made = command("report", "delivery metrics for a period, and what changed", "campaign")
    made.add_argument("--vs", default="", help="compare with: previous, a Bob period, or FROM..TO")
    made.add_argument("--by", choices=["total", "day"], default="total", help="one table for the period, or by day")
    made.add_argument("--campaign", default="", help="only these campaigns: ids, or part of the name")
    made = command("budget", "expected spend against actual", "insertion-order")
    made.add_argument("--campaign", default="", help="only these campaigns: ids, or part of the name")
    made = command("impression-loss", "lost impressions by reason")
    made.add_argument("--name", default="", help="only these insertion orders: ids, or part of the name")
    made = command("reach", "unique reach and average frequency", "campaign")
    made.add_argument("--name", default="", help="only these rows: ids, or part of the name")
    commands.add_parser("check-setup", help="try the key, the access and each report")
    return parser


def main(argv: list[str] | None = None, google=None, sleep=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        # Dates first: a wrong one shouldn't need a key to be noticed.
        found = [] if args.command == "check-setup" else windows(args.period, args.start, args.end,
                                                                 getattr(args, "vs", ""))
        advertiser = os.environ.get("BOB_RESOURCE_ID", "").strip()
        if not re.fullmatch(r"\d+", advertiser):
            raise Dv360Error("no DV360 advertiser for this run: the Admin adds it by its advertiser ID")
        out = Path(os.environ.get("BOB_DATA_DIR") or Path.home() / ".dv-360") / advertiser
        queries = Queries(google or Google(load_key()), advertiser, out, **({"sleep": sleep} if sleep else {}))
        if args.command == "check-setup":
            text, good = setup.run(queries)
            print(text)
            return 0 if good else 1
        top = max(1, args.top)
        if args.command == "report":
            print(report.run(queries, found, args.level, args.by, args.campaign, top, out))
        elif args.command == "budget":
            print(budget.run(queries, found[0], args.level, args.campaign, top, out))
        elif args.command == "impression-loss":
            print(loss.run(queries, found[0], args.name, top, out))
        else:
            print(reach.run(queries, found[0], args.level, args.name, top, out))
    except (Dv360Error, PeriodError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except CommandError as exc:
        return exc.code or 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

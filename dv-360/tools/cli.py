"""The plugin's commands: `python run.py <command> ...` (package.yaml)."""

from __future__ import annotations

import argparse
import sys


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="dv-360")
    sub = root.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch", help="pull DV360 data into the advertiser's data folder")
    fetch.add_argument("--query", default="", help="the dataset's name")
    fetch.add_argument("--report", default="", help="your own report definition, a .json file")
    fetch.add_argument("--from", dest="start", default="", help="first day, YYYY-MM-DD")
    fetch.add_argument("--to", dest="end", default="", help="last day, YYYY-MM-DD; yesterday when left out")
    fetch.add_argument("--days", type=int, default=0, help="the last N days, instead of --from")
    fetch.add_argument("--all", action="store_true", help="what most questions need")
    fetch.add_argument("--again", action="store_true", help="pull it again though it was pulled today: only when the person says the numbers changed")
    script = sub.add_parser("script", help="run a script on the pulled data and show its checked tables")
    script.add_argument("--file", required=True, help="the script, a .py file")
    sub.add_parser("check-setup", help="try the key, the access and each report")
    return root


def main(argv: list[str], google=None, sleep=None) -> int:
    args = parser().parse_args(argv)
    if args.command == "script":                  # needs no key and no network
        from dv360.run import main as run_script

        return run_script(args.file)
    from commands import fetch, setup
    from commands.client import Dv360Error, Google, load_key
    from commands.queries import Queries
    from dv360.paths import NoAdvertiser, advertiser, data_dir

    try:
        if args.command == "fetch":
            wanted = fetch.wanted(args)           # a wrong date or name shouldn't need a key to be noticed
        queries = Queries(google or Google(load_key()), advertiser(), data_dir(), **({"sleep": sleep} if sleep else {}))
        if args.command == "check-setup":
            text, good = setup.run(queries)
            print(text)
            return 0 if good else 1
        for dataset, period in wanted:
            print(fetch.pull(queries, dataset, period, again=args.again), flush=True)
    except (Dv360Error, NoAdvertiser, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0

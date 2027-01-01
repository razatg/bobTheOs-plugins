"""The plugin's commands: `python run.py <command> ...` (package.yaml)."""

from __future__ import annotations

import argparse

from commands.errors import CommandError


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="google-ads-dist")
    sub = root.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch", help="pull Google Ads data into the account's data folder")
    fetch.add_argument("--query")
    fetch.add_argument("--gaql")
    fetch.add_argument("--from", dest="from_date")
    fetch.add_argument("--to")
    fetch.add_argument("--days", type=int)
    fetch.add_argument("--all", action="store_true")
    fetch.add_argument("--again", action="store_true")
    sub.add_parser("check-config")
    script = sub.add_parser("script", help="run a script on the pulled data and show its checked tables")
    script.add_argument("--file", required=True)
    bids = sub.add_parser("bid-budget-propose", help="save bid and budget changes as a proposal to approve")
    bids.add_argument("--changes", required=True)
    bids.add_argument("--rationale", default="")
    ads = sub.add_parser("ads-propose", help="save edits to ads' text, images and videos as a proposal to approve")
    ads.add_argument("--changes")
    ads.add_argument("--images", action="append", help="a creative, an image set or an image file; repeat for more")
    ads.add_argument("--rationale", default="")
    campaigns = sub.add_parser("campaign-propose", help="save new campaigns, new ad groups and changes to campaigns "
                               "and ad groups as a proposal to approve")
    campaigns.add_argument("--plan", required=True)
    campaigns.add_argument("--images", action="append", help="a creative, an image set or an image file; repeat")
    campaigns.add_argument("--rationale", default="")
    image_set = sub.add_parser("image-set", help="download image assets as an image set for a plugin that makes images")
    image_set.add_argument("--assets", required=True)
    return root


def _command(name: str):
    """The function behind a command, imported only when it runs."""
    from importlib import import_module

    module, function = {"fetch": ("fetch", "fetch"), "check-config": ("config", "check_config"),
                        "bid-budget-propose": ("bid_budget_propose", "bid_budget_propose"),
                        "ads-propose": ("ads_propose", "ads_propose"),
                        "campaign-propose": ("campaign_propose", "campaign_propose"),
                        "image-set": ("image_set", "image_set")}[name]
    return getattr(import_module(f"commands.{module}"), function)


def main(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "script":
            from gads.run import main as run_script

            return run_script(args.file)
        _command(args.command)(args)
    except CommandError:
        return 1
    return 0

"""The plugin's commands: `python run.py <command> ...` (package.yaml)."""

from __future__ import annotations

import argparse

from commands.errors import CommandError


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="google-ads-dist")
    sub = root.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch", help="pull Google Ads data into the account's data folder")
    fetch.add_argument("--query")
    fetch.add_argument("--from", dest="from_date")
    fetch.add_argument("--to")
    fetch.add_argument("--days", type=int)
    fetch.add_argument("--all", action="store_true")
    fetch.add_argument("--again", action="store_true")
    sub.add_parser("check-config")
    script = sub.add_parser("script", help="run a script on the pulled data and show its checked tables")
    script.add_argument("--file", required=True)
    for name, about in (("bid-budget-propose", "save bid and budget changes as a proposal to approve"),
                        ("ad-text-propose", "save headline and description edits as a proposal to approve")):
        propose = sub.add_parser(name, help=about)
        propose.add_argument("--changes", required=True)
        propose.add_argument("--rationale", default="")
    images = sub.add_parser("ad-images-propose", help="save image edits as a proposal to approve")
    images.add_argument("--images")
    images.add_argument("--changes")
    images.add_argument("--rationale", default="")
    image_set = sub.add_parser("image-set", help="download image assets as an image set for a plugin that makes images")
    image_set.add_argument("--assets", required=True)
    return root


def _command(name: str):
    """The function behind a command, imported only when it runs."""
    from importlib import import_module

    module, function = {"fetch": ("fetch", "fetch"), "check-config": ("config", "check_config"),
                        "bid-budget-propose": ("bid_budget_propose", "bid_budget_propose"),
                        "ad-text-propose": ("text_propose", "ad_text_propose"),
                        "ad-images-propose": ("image_propose", "ad_images_propose"),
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

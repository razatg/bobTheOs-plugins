"""Checking each edit's ad in today's pulls, for ads-propose."""

from __future__ import annotations

from .errors import die

PLACE = ("campaign_id", "campaign_name", "ad_group_id", "ad_group_name")


def checked(changes: list[tuple[dict, list[str]]], ads: dict[str, dict], excluded: set[str],
            inventory: str) -> tuple[list[dict], list[str]]:
    """The edits, each with its ad's campaign and ad group, and every problem with them."""
    problems = []
    for number, (change, errors) in enumerate(changes, 1):
        ad = ads.get(change["ad_id"])
        errors = errors + _ad_errors(ad, excluded, inventory)
        problems += [f"#{number} (ad {change['ad_id'] or '?'}): {error}" for error in errors]
        change.update({key: ad[key] for key in PLACE} if ad else {})
    return [change for change, _ in changes], problems


def stop_if(problems: list[str]) -> None:
    if problems:
        die("nothing was saved; these could not go live:\n" + "\n".join(problems))


def _ad_errors(ad: dict | None, excluded: set[str], inventory: str) -> list[str]:
    if ad is None:
        return [f"not an ad in today's {inventory}: removed, in a paused campaign or ad group, or mistyped"]
    if not ad["enabled"]:
        return ["the ad is not enabled"]
    if ad["campaign_id"] in excluded:
        return ["its campaign is excluded by the account's rules"]
    return []

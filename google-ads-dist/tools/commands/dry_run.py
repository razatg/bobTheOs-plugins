"""Google's own check of a proposal before anyone approves it: the operations the apply step would send, sent with
validate_only, so Google checks everything and changes nothing. Also Google's ids for place and language names.

Needs the person's own Google sign-in and the network, as fetch does."""

from __future__ import annotations

import os
import re

from apply.main import ApplyError, google_client
from apply.mutations import TempIds, asset_operations, message, mutate, rejected, search
from gads import account

from .errors import die


def client():
    """The Google Ads client for the person's own sign-in, through the client's manager account if any."""
    sign_in = os.environ.get("BOB_SIGN_IN_FILE", "")
    if not sign_in:
        die("checking with Google needs your own Google sign-in: sign in to google-ads-dist under PLUGINS in Bob's "
            "panel, then ask again", error_code="SIGN_IN_REQUIRED")
    return google_client(sign_in, str(account.settings().get("mcc_id") or ""))


def check(google, found: dict[str, dict], build) -> list[str]:
    """Google's verdict on the operations `build(names, ids)` makes ((operation, label) pairs), with the new images
    and videos in `found` created in the same request. Each problem names what it is about; none when Google
    accepts all of it."""
    ids = TempIds()
    assets, names = asset_operations(google, account.customer_id(), found, ids)
    labelled = [(operation, f"new image or video {ref}") for operation, ref in zip(assets, names)] + build(names, ids)
    try:
        mutate(google, account.customer_id(), [operation for operation, _ in labelled], validate_only=True)
    except Exception as exc:
        if getattr(exc, "failure", None) is None:
            die(f"could not reach Google to check the proposal: {message(exc)}")
        bad, unclear = rejected(google, exc)
        return [f"{labelled[position][1]}: {text}" for position, text in sorted(bad.items())] + \
            [f"Google: {text}" for text in unclear]
    return []


def locations(google, values: list) -> tuple[dict[str, str], list[str]]:
    """Google's location id for each value: an id as it is, a name looked up. A name that matches no place, or
    more than one, is a problem to settle with an id."""
    ids, names = {}, []
    for value in values:
        text = str(value).strip()
        digits = re.sub(r"^geoTargetConstants/", "", text)
        (ids.__setitem__(text, digits) if digits.isdigit() else names.append(text))
    if not names:
        return ids, []
    request = google.get_type("SuggestGeoTargetConstantsRequest")
    request.locale = "en"
    request.location_names.names.extend(sorted(set(names)))
    try:
        found = google.get_service("GeoTargetConstantService").suggest_geo_target_constants(request=request)
    except Exception as exc:
        raise ApplyError(f"could not look up places with Google: {message(exc)}") from None
    return _places(ids, names, found)


def _places(ids: dict[str, str], names: list[str], found) -> tuple[dict[str, str], list[str]]:
    matches: dict[str, list] = {}
    for suggestion in found.geo_target_constant_suggestions:
        place = suggestion.geo_target_constant
        if str(place.name).casefold() == str(suggestion.search_term).casefold():
            matches.setdefault(str(suggestion.search_term).casefold(), []).append(place)
    problems = []
    for name in names:
        places = matches.get(name.casefold(), [])
        if len(places) == 1:
            ids[name] = str(places[0].id)
        elif places:
            problems.append(f"{name!r} is more than one place; give its id: " + "; ".join(
                f"{place.id} {place.canonical_name} ({place.target_type})" for place in places))
        else:
            problems.append(f"Google knows no place called {name!r}")
    return ids, problems


def languages(google, values: list) -> tuple[dict[str, str], list[str]]:
    """Google's language id for each value: an id, a code (en) or a name (English)."""
    wanted = [str(value).strip() for value in values]
    if all(re.sub(r"^languageConstants/", "", value).isdigit() for value in wanted):
        return {value: re.sub(r"^languageConstants/", "", value) for value in wanted}, []
    rows = search(google, account.customer_id(), "SELECT language_constant.id, language_constant.code, "
                  "language_constant.name FROM language_constant", "Google's languages")
    known = {}
    for row in rows:
        known[str(row.language_constant.code).casefold()] = known[str(row.language_constant.name).casefold()] = \
            str(row.language_constant.id)
    ids, problems = {}, []
    for value in wanted:
        digits = re.sub(r"^languageConstants/", "", value)
        found = digits if digits.isdigit() else known.get(value.casefold())
        (ids.__setitem__(value, found) if found else problems.append(f"Google knows no language {value!r}"))
    return ids, problems

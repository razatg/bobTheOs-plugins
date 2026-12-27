"""What the ads and campaign steps share: Google's request, its errors, and new image and video assets.

Each new asset gets a temporary id (a negative number) so one request can create it and use it. A propose command
sends the same operations with validate_only, so Google checks everything and changes nothing.
"""

from __future__ import annotations

import hashlib
import re
import time
from collections import defaultdict
from itertools import count
from types import SimpleNamespace

from .main import ApplyError, plan_file

MAX_BYTES = 5_000_000
JPEG_FRAMES = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
YOUTUBE = re.compile(r"^(?:https?://)?(?:www\.|m\.)?(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/|live/)|"
                     r"youtu\.be/)([A-Za-z0-9_-]{11})")
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
# Google's errors that say "try again": another change to the same thing at that moment, or a passing fault.
RETRYABLE = ("CONCURRENT_MODIFICATION", "TRANSIENT_ERROR", "INTERNAL_ERROR", "RESOURCE_TEMPORARILY_EXHAUSTED",
             "DEADLINE_EXCEEDED")
BATCH = 100       # operations per request when each stands alone, well inside Google's limits
RETRIES = 3       # more tries for what Google refused with a retryable error, waiting 2, 4 then 8 seconds


class TempIds:
    """Temporary resource ids for one request: -1, -2, ..."""

    def __init__(self):
        self._next = count(1)

    def next(self) -> int:
        return -next(self._next)


def youtube_id(value: str) -> str:
    """The video id of a YouTube link or id; empty if it is neither."""
    text = str(value or "").strip()
    match = YOUTUBE.match(text)
    return match.group(1) if match else text if VIDEO_ID.match(text) else ""


def image_info(data: bytes, name: str) -> dict:
    """Type, size, dimensions and shape of a PNG or JPEG; ApplyError for anything Google won't take."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        info = {"width": int.from_bytes(data[16:20], "big"), "height": int.from_bytes(data[20:24], "big"),
                "mime": "IMAGE_PNG"}
    elif data.startswith(b"\xff\xd8"):
        info = _jpeg_info(data, name)
    else:
        raise ApplyError(f"{name} is not a PNG or JPEG")
    if len(data) > MAX_BYTES:
        raise ApplyError(f"{name} is {len(data) / 1e6:.1f} MB; Google takes images up to 5 MB")
    return {**info, "bytes": len(data), "shape": shape(info["width"], info["height"])}


def shape(width: int, height: int) -> str:
    """The app-ad shape an image's dimensions are closest to, or its ratio when it is none of them."""
    ratio = width / height if height else 0
    for name, wanted in (("landscape", 1.91), ("square", 1.0), ("portrait", 0.8)):
        if abs(ratio - wanted) <= 0.02 * wanted:
            return name
    return f"{ratio:.2f}:1"


def _jpeg_info(data: bytes, name: str) -> dict:
    """A JPEG's dimensions, from its first frame header."""
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker, i = data[i + 1], i + 2
        if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
            continue
        length = int.from_bytes(data[i:i + 2], "big")
        if length < 2 or i + length > len(data):
            break
        if marker in JPEG_FRAMES:
            return {"width": int.from_bytes(data[i + 5:i + 7], "big"),
                    "height": int.from_bytes(data[i + 3:i + 5], "big"), "mime": "IMAGE_JPEG"}
        i += length
    raise ApplyError(f"could not read the size of the JPEG {name}")


def media(plan: dict, refs: set[str]) -> dict[str, dict]:
    """The new images and videos the changes use, by ref: an image file the proposal lists (checked against the
    digest approved) or `youtube:<id>`. Existing assets (`asset:<id>`) need nothing."""
    digests = plan.get("image_sha256") or {}
    found = {}
    for ref in sorted(refs):
        if ref.startswith("youtube:"):
            found[ref] = {"youtube": ref.split(":", 1)[1]}
        elif not ref.startswith("asset:"):
            data = plan_file(plan, ref).read_bytes()
            if digests.get(ref) and hashlib.sha256(data).hexdigest() != digests[ref]:
                raise ApplyError(f"{ref} changed after it was approved")
            found[ref] = {"data": data, **image_info(data, ref)}
    return found


def asset_operations(client, account: str, found: dict[str, dict], ids: TempIds) -> tuple[list, dict[str, str]]:
    """MutateOperations creating each new asset, and each ref's resource name (temporary until sent)."""
    operations, names = [], {}
    for ref, item in found.items():
        operation = client.get_type("MutateOperation")
        asset = operation.asset_operation.create
        asset.resource_name = names[ref] = f"customers/{account}/assets/{ids.next()}"
        if "youtube" in item:
            asset.youtube_video_asset.youtube_video_id = item["youtube"]
        else:
            asset.name = f"Bob {ref.rsplit('/', 1)[-1]} {hashlib.sha256(item['data']).hexdigest()[:8]}"
            asset.image_asset.data = item["data"]
            asset.image_asset.mime_type = getattr(client.enums.MimeTypeEnum, item["mime"])
        operations.append(operation)
    return operations, names


def resource(account: str, ref: str, names: dict[str, str]) -> str:
    """An asset's resource name: one made in this run, or one the account has (`asset:<id>` or a bare id)."""
    if ref in names:
        return names[ref]
    return f"customers/{account}/assets/{ref.split(':', 1)[-1]}"


def mutate(client, account: str, operations: list, *, validate_only: bool = False, partial: bool = False):
    """Send MutateOperations in one request: all or nothing unless `partial`."""
    request = client.get_type("MutateGoogleAdsRequest")
    request.customer_id = account
    request.mutate_operations.extend(operations)
    request.partial_failure = partial
    request.validate_only = validate_only
    return client.get_service("GoogleAdsService").mutate(request=request)


def retryable(reason: str) -> bool:
    """Whether Google refused it with an error that says to try again."""
    return any(code in reason for code in RETRYABLE)


def send(client, call, operations: list, *, wait=None) -> tuple[dict[int, object], dict[int, str], dict[int, str]]:
    """Send operations that each stand alone (partial failure), a batch at a time, one batch after another.
    `call(batch)` sends one batch and returns Google's response. What Google refuses with an error worth retrying
    goes again, up to RETRIES times. Returns, by operation number: Google's result for each one made, why each was
    refused, and why each is unknown (no clear answer: it may have been made)."""
    made: dict[int, object] = {}
    refused: dict[int, str] = {}
    unknown: dict[int, str] = {}
    for start in range(0, len(operations), BATCH):
        todo = list(range(start, min(start + BATCH, len(operations))))
        for attempt in range(RETRIES + 1):
            ok, failed, unclear = _attempt(client, call, operations, todo)
            made.update(ok)
            refused.update(failed)
            unknown.update(unclear)
            todo = [index for index, reason in failed.items() if retryable(reason)] if attempt < RETRIES else []
            if not todo:
                break
            for index in todo:
                refused.pop(index)
            (wait or time.sleep)(2 ** (attempt + 1))
    return made, refused, unknown


def _attempt(client, call, operations: list, todo: list[int]):
    """One request for these operations: (results made, refused, unknown), each by operation number."""
    try:
        response = call([operations[index] for index in todo])
    except Exception as exc:
        if getattr(exc, "failure", None) is None:     # no answer from Google: each may or may not be made
            return {}, {}, {index: message(exc) for index in todo}
        return {}, _refused_whole(client, exc, todo), {}
    return _answered(client, response, todo)


def _refused_whole(client, exc, todo: list[int]) -> dict[int, str]:
    """Google refused the request as a whole, so none of it was made: each one's reason, or the request's."""
    mapped, unmapped = rejected(client, exc)
    other = "; ".join(unmapped or sorted(set(mapped.values()))) or message(exc)
    return {index: mapped.get(position, other) for position, index in enumerate(todo)}


def _answered(client, response, todo: list[int]):
    """Google's answer to a request where each operation stands alone."""
    mapped, unmapped = rejected(client, response)
    failed = {todo[position]: reason for position, reason in mapped.items() if position < len(todo)}
    if unmapped:                                       # an error Google tied to no operation: the rest are unclear
        return {}, failed, {index: "; ".join(unmapped) for index in todo if index not in failed}
    results = list(getattr(response, "mutate_operation_responses", None) or getattr(response, "results", None) or [])
    return {index: results[position] if position < len(results) else None
            for position, index in enumerate(todo) if index not in failed}, failed, {}


def retrying(send_once, *, wait=None):
    """send_once() for a request that is all or nothing, sent again while Google refuses it only with errors
    worth retrying (at most RETRIES more times); any other refusal or no answer is raised as it came."""
    for attempt in range(RETRIES + 1):
        try:
            return send_once()
        except Exception as exc:
            failure = getattr(exc, "failure", None)
            reasons = [str(getattr(error, "error_code", "")) for error in getattr(failure, "errors", None) or []]
            if attempt == RETRIES or not reasons or not all(retryable(reason) for reason in reasons):
                raise
            (wait or time.sleep)(2 ** (attempt + 1))


def created(response, operations: list, names: dict[str, str]) -> dict[str, str]:
    """The real resource names of the assets a request created, by ref."""
    temporary = {name: ref for ref, name in names.items()}
    results = list(getattr(response, "mutate_operation_responses", []) or [])
    real = {}
    for operation, result in zip(operations, results):
        name = operation.asset_operation.create.resource_name
        if name in temporary:
            real[temporary[name]] = result.asset_result.resource_name
    return real


def rejected(client, error_or_response) -> tuple[dict[int, str], list[str]]:
    """Google's errors by operation number, and those it tied to no operation."""
    mapped: dict[int, list[str]] = defaultdict(list)
    unmapped = []
    for error in _errors(client, error_or_response):
        location = getattr(error, "location", None)
        index = next((int(getattr(e, "index", 0)) for e in getattr(location, "field_path_elements", []) or []
                      if getattr(e, "field_name", "") in ("mutate_operations", "operations")), None)
        detail = str(getattr(error, "message", "Google Ads rejected it"))
        code = str(getattr(error, "error_code", "") or "").replace("\n", " ").strip()
        detail += f" [{code}]" if code else ""
        if index is None:
            unmapped.append(detail)
        else:
            mapped[index].append(detail)
    return {index: "; ".join(messages) for index, messages in mapped.items()}, unmapped


def _errors(client, found) -> list:
    failure = getattr(found, "failure", None)
    if failure is not None:     # GoogleAdsException
        return list(failure.errors)
    status = getattr(found, "partial_failure_error", None)
    if not status or not int(getattr(status, "code", 0) or 0):
        return []
    failure_type = type(client.get_type("GoogleAdsFailure"))
    errors = [error for detail in getattr(status, "details", []) or []
              for error in failure_type.deserialize(detail.value).errors]
    # A failure with no errors in it names no change: an error tied to no operation, so the rest stay unclear.
    return errors or [SimpleNamespace(message="Google Ads reported a failure it tied to no change", location=None,
                                      error_code="")]


def message(exc: Exception) -> str:
    failure = getattr(exc, "failure", None)
    if failure is None:
        return str(exc)
    request_id = str(getattr(exc, "request_id", "") or "").strip()
    return "; ".join([str(error.message) for error in failure.errors] + ([f"request_id={request_id}"] if request_id else []))


def search(client, account: str, query: str, what: str) -> list:
    try:
        return list(client.get_service("GoogleAdsService").search(customer_id=account, query=query))
    except Exception as exc:
        raise ApplyError(f"could not read {what}: {message(exc)}") from None

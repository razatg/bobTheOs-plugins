"""Scripts read Google Ads data only through the library (load, latest, inventory), so its fixes always apply.

While a script runs, opening or listing anything in the pulled data (raw/) is refused unless the library itself is
doing it. Python's audit hooks see every open and every directory listing, whichever library makes them.
"""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

_depth = 0
_watched: Path | None = None


class DirectReadError(PermissionError):
    """A script read the pulled data itself."""


@contextlib.contextmanager
def allowed():
    global _depth
    _depth += 1
    try:
        yield
    finally:
        _depth -= 1


def watch(folder: Path) -> None:
    """From now on, refuse reads of `folder` outside the library. Once per process (an audit hook stays)."""
    global _watched
    if _watched is None:
        sys.addaudithook(_hook)
    _watched = folder.resolve()


def _hook(event: str, args: tuple) -> None:
    if _depth or _watched is None or event not in {"open", "os.listdir", "os.scandir", "glob.glob"}:
        return
    target = args[0] if args else None
    if isinstance(target, int) or target is None:
        return
    try:
        path = Path(target if isinstance(target, str) else bytes(target).decode() if isinstance(target, bytes)
                    else str(target)).resolve()
    except (TypeError, ValueError, OSError):
        return
    if path == _watched or _watched in path.parents:
        raise DirectReadError("read Google Ads data with gads.load (or latest, inventory), not from its files: "
                              "the library picks the right pulls and never counts a day twice")

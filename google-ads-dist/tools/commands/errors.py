"""How a command stops: a plain message, and for a missing sign-in the code Bob acts on (BOB_ERROR_CODE)."""

from __future__ import annotations

import sys
from typing import NoReturn


class CommandError(SystemExit):
    def __init__(self, message: str, code: int = 1):
        super().__init__(code)
        self.message = message


def die(message: str, *, error_code: str = "") -> NoReturn:
    if error_code:
        print(f"BOB_ERROR_CODE={error_code}", file=sys.stderr)
    print(f"error: {message}", file=sys.stderr)
    raise CommandError(message)

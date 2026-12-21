"""google-ads-dist's commands as Bob runs them: `python run.py <command> ...` (package.yaml).

`tools/` holds the library scripts import (`gads`) and the commands; the folder itself holds `apply` (making approved
changes live). Relative paths in options are read in the account's data folder Bob hands the run (BOB_DATA_DIR).
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    sys.path[:0] = [str(HERE / "tools"), str(HERE)]
    from cli import main as cli

    if os.environ.get("BOB_DATA_DIR"):
        os.chdir(os.environ["BOB_DATA_DIR"])
    return cli(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())

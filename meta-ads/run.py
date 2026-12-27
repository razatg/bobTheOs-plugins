"""meta-ads' commands as Bob runs them: `python run.py <command> ...` (package.yaml).

`tools/` holds the commands and the rules they share with `apply/`, which makes approved changes live. Relative paths
in options are read in the account's data folder Bob hands the run (BOB_DATA_DIR).
"""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main() -> int:
    sys.path.insert(0, str(HERE / "tools"))
    from meta_ads import main as cli

    if os.environ.get("BOB_DATA_DIR"):
        os.chdir(os.environ["BOB_DATA_DIR"])
    return cli()


if __name__ == "__main__":
    raise SystemExit(main())

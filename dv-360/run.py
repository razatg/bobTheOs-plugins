"""dv-360's commands as Bob runs them: `python run.py <command> ...` (package.yaml).

`tools/` holds the library scripts import (`dv360`) and the commands. Relative paths in options are read in the data
folder Bob hands the run (BOB_DATA_DIR).
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))


def main(argv: list[str]) -> int:
    from cli import main as cli

    if os.environ.get("BOB_DATA_DIR"):
        os.chdir(os.environ["BOB_DATA_DIR"])
    return cli(argv)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

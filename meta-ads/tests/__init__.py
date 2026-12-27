"""meta-ads' tests: made-up data and a fake Meta server, no keys and no network. The plugin's code is found the way
run.py and apply/ find it (tools/ and the folder itself)."""

import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
for folder in (PLUGIN, PLUGIN / "tools"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

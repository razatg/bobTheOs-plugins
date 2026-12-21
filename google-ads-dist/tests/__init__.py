"""google-ads-dist's tests: made-up data only, no keys and no network. The plugin's code is found the way run.py
finds it (tools/ and the folder itself), and each test gets a data folder of its own (BOB_DATA_DIR)."""

import sys
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1]
for folder in (PLUGIN, PLUGIN / "tools"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

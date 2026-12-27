"""Making approved Meta changes live. Bob runs it, through bob_make_live, after a person approved the proposal."""

import sys
from pathlib import Path

TOOLS = str(Path(__file__).resolve().parents[1] / "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

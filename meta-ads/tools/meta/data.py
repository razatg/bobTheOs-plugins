"""The reports `report` saved in the account's data folder, read as tables. load() notes what it read, so output()
can check a table's totals against it."""

from __future__ import annotations

import os
import re
from pathlib import Path

from .measures import NOT_SUMMED, RATIOS, SUMMED

FILE = re.compile(r"^meta-report-(?P<what>[a-z_-]+)-(?P<by>total|day|week)-(?P<start>[\d-]{10})_(?P<end>[\d-]{10})\.csv$")
LEVELS = ("ad_account", "campaign", "adset", "ad")


class LoadError(Exception):
    """The report asked for isn't saved: says what to run."""


def folder() -> Path:
    return Path(os.environ.get("BOB_OUTPUT_DIR") or os.environ.get("BOB_DATA_DIR") or ".").resolve()


def reports():
    """Every saved report: level, breakdown, by, start, end and its file, newest period first."""
    import pandas as pd

    rows = []
    for path in sorted(folder().glob("meta-report-*.csv")):
        match = FILE.match(path.name)
        if match:
            level = next((level for level in LEVELS if match["what"] == level or match["what"].startswith(f"{level}-")), "")
            rows.append({"level": level, "breakdown": match["what"][len(level) + 1:], "by": match["by"],
                         "start": match["start"], "end": match["end"], "file": path.name})
    columns = ["level", "breakdown", "by", "start", "end", "file"]
    return pd.DataFrame(rows, columns=columns).sort_values(["start", "file"], ascending=[False, True], ignore_index=True)


def load(file: str):
    """One saved report, by its file name (from reports(), or as `report` printed it). Ids and names stay text;
    measures and ratios become numbers (NA: none)."""
    import pandas as pd

    from .output import note_load

    path = folder() / Path(file).name
    if not FILE.match(path.name) or not path.is_file():
        raise LoadError(f"no saved report {file!r}: run `report` for that level and period first; reports() lists "
                        "what is saved")
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    numbers = {column: pd.to_numeric(frame[column].replace({"NA": None, "": None}), errors="coerce")
               for column in (*SUMMED, *NOT_SUMMED, *RATIOS) if column in frame.columns}
    frame = frame.assign(**numbers)
    note_load(path.name, frame)
    return frame

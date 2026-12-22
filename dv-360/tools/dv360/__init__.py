"""DV360 data for your own scripts. Run a script with the plugin's `script` command:

    from dv360 import load, totals, periods, output

    week = load("delivery_daily", periods.last_week())
    output(totals(week, by="campaign"), "Last week by campaign")

load(), latest() and inventory() read what `fetch` pulled; totals() and add_ratios() work rates out from totals;
named() picks rows by campaign, insertion order or line item name; pacing() sets budgets against delivery;
every_hour() puts in the hours with no ads; output() shows a table after it passes the checks (dv360.output). See the
skill for the datasets and their columns.
"""

from . import periods
from .budgets import pacing
from .data import LoadError, inventory, latest, load
from .hours import every_hour
from .metrics import add_ratios, divide, totals
from .names import named
from .output import output

__all__ = ["periods", "pacing", "LoadError", "inventory", "latest", "load", "every_hour", "add_ratios", "divide",
           "totals", "named", "output"]

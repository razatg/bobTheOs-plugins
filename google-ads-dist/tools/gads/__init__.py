"""Google Ads data for your own scripts. Run a script with the plugin's `script` command:

    from gads import load, totals, cpa, add_ratios, periods, output

    week = load("campaign_daily", periods.last_week())
    output(cpa(week, by="campaign_name"), "CPA by campaign")

load()/latest()/inventory() read what `fetch` pulled; totals(), cpa() and add_ratios() work metrics out from totals;
named() picks rows by campaign, ad group or asset name;
output() shows a table after it passes the checks (gads.output). See the skill for the datasets and their columns.
"""

from . import account, periods
from .data import LoadError, datasets, inventory, latest, load
from .metrics import add_ratios, cpa, cpc, cpi, ctr, divide, totals, with_goal
from .names import named
from .output import output

__all__ = ["account", "periods", "LoadError", "datasets", "inventory", "latest", "load", "add_ratios", "cpa", "cpc",
           "cpi", "ctr", "divide", "totals", "with_goal", "named", "output"]

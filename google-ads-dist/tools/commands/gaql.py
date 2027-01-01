"""`fetch --gaql <name>.sql`: pull with a Google Ads query the agent wrote, so Google filters the data and only what
the question needs comes back. The file's name becomes the dataset's name, read with load() like any other.

A query is run only if it is one SELECT from a resource the plugin's own queries use, names every column (as the
library's columns are named: cost, installs, clicks ...), and takes its dates from --from and --to. Fetch adds a
row limit. A query that selects segments.date gives one row per day: its name ends in _daily.
"""

from __future__ import annotations

import re
from pathlib import Path

from .errors import die
from gads.paths import QUERIES, QUERY_FILE, raw_dir

ROW_LIMIT = 100_000
DATES = ("{start_date}", "{end_date}")
NAME = re.compile(r"[a-z][a-z0-9_]{2,60}")
ALIAS = re.compile(r"(?is)\sAS\s+[a-z_][a-z0-9_]*$")


def own_query(file: str) -> str:
    """Check the agent's query, keep it with the account's data, and give the dataset's name."""
    path = Path(file).expanduser()
    if not path.is_file() or path.suffix != ".sql":
        die(f"{file} is not a .sql file in this conversation")
    text = path.read_text()
    problems = problems_in(path.stem, text)
    if problems:
        die("the query was not run:\n" + "\n".join(f"- {problem}" for problem in problems))
    folder = raw_dir() / path.stem
    folder.mkdir(parents=True, exist_ok=True)
    (folder / QUERY_FILE).write_text(text)
    return path.stem


def problems_in(name: str, text: str) -> list[str]:
    body = re.sub(r"(?m)--.*$", "", text).strip().rstrip(";").strip()
    checks = (_name(name), _one_select(body), _resource(body), _dates(body), _daily(name, body), _named(body),
              _no_limit(body))
    return [problem for problem in checks if problem]


def limited(text: str) -> str:
    """The query as run: at most one row over the limit, so a query that asks for too much is told so."""
    return f"{text.strip().rstrip(';')}\nLIMIT {ROW_LIMIT + 1}"


def resources() -> set[str]:
    """What the plugin's own queries read: the resources an agent's query may read too."""
    return {match[1].lower() for path in QUERIES.glob("*.sql")
            for match in [re.search(r"(?is)\bFROM\s+([a-z_]+)", path.read_text())] if match}


def _name(name: str) -> str:
    if not NAME.fullmatch(name):
        return "name the file in lower-case letters, digits and _ (it becomes the dataset's name)"
    if (QUERIES / f"{name}.sql").exists():
        return f"{name} is one of the plugin's own queries: give yours another name"
    return ""


def _one_select(body: str) -> str:
    return "" if re.match(r"(?is)SELECT\s", body) and ";" not in body else "one SELECT query only"


def _resource(body: str) -> str:
    found = re.search(r"(?is)\bFROM\s+([a-z_]+)", body)
    allowed = resources()
    return "" if found and found[1].lower() in allowed else f"FROM one of: {', '.join(sorted(allowed))}"


def _dates(body: str) -> str:
    others = set(re.findall(r"\{[^}]*\}", body)) - set(DATES)
    if others:
        return f"only {DATES[0]} and {DATES[1]} may be filled in, not {', '.join(sorted(others))}"
    if not all(date in body for date in DATES):
        return 'take the dates as segments.date BETWEEN "{start_date}" AND "{end_date}": fetch fills them from --from and --to'
    return ""


def _daily(name: str, body: str) -> str:
    daily = bool(re.search(r"(?i)\bsegments\.date\b", _select_part(body)))
    if daily == name.endswith("_daily"):
        return ""
    return "a query that selects segments.date (one row per day) has a name ending in _daily, and only such a query"


def _named(body: str) -> str:
    fields = [field.strip() for field in _select_part(body).split(",") if field.strip()]
    unnamed = [field for field in fields if not ALIAS.search(field)]
    if not unnamed:
        return ""
    return ("name every column with AS, the way the library names them (cost_micros / 1000000 AS cost, "
            f"biddable_app_install_conversions AS installs ...): {', '.join(unnamed[:5])}")


def _no_limit(body: str) -> str:
    return "leave LIMIT out: fetch adds its own row limit" if re.search(r"(?i)\bLIMIT\b", body) else ""


def _select_part(body: str) -> str:
    found = re.search(r"(?is)^SELECT\s+(.*?)\s+FROM\s", body)
    return found[1] if found else ""

"""Finding rows by what their names say. Names are often joined by underscores (Brand_App_Mumbai_Install), where a
whole-word search finds nothing, so this looks for the text anywhere in a name.

    named(table, "Mumbai", "Kochi")     rows with either in any name; `matched` says which

Capitals don't matter, and a space, _ - + and the like count as the same thing. The names it matched are listed under
the tables, so a wrong one shows. Finding nothing stops the script: that is about the names, never a "no spend".
"""

from __future__ import annotations

import difflib
import re

from .data import LoadError
from .output import note_names

NAMES = ("campaign_name", "ad_group_name", "asset_name")


def named(table, *texts: str):
    """The table's rows whose names contain any of the texts, with a `matched` column to group by."""
    columns = [column for column in NAMES if column in table.columns]
    if not columns:
        raise LoadError(f"this table has no names to look in; named() needs one of {', '.join(NAMES)}")
    if not texts or not all(isinstance(text, str) and _plain(text).strip() for text in texts):
        raise LoadError('named() needs the text to look for: named(table, "Mumbai", "Kochi")')
    names = table[columns].fillna("").astype(str)
    plain = {name: _plain(name) for name in set(names.to_numpy().ravel())}
    hits: list[list[str]] = [[] for _ in range(len(table))]
    for text in dict.fromkeys(texts):
        wanted, matched = _plain(text).strip(), []
        for hit, row in zip(hits, names.itertuples(index=False, name=None)):
            name = next((name for name in row if wanted in plain[name]), None)
            if name is not None:
                hit.append(text)
                matched.append(name)
        if not matched:
            raise LoadError(_nothing(text, columns, len(table), plain))
        note_names(text, matched)
    keep = [bool(hit) for hit in hits]
    return table[keep].assign(matched=[" + ".join(hit) for hit in hits if hit])


def _plain(name: str) -> str:
    return re.sub(r"[\W_]+", " ", name.casefold())


def _nothing(text: str, columns: list[str], rows: int, plain: dict[str, str]) -> str:
    words = {word for name in plain.values() for word in name.split()}
    close = list(dict.fromkeys(found for word in _plain(text).split()
                               for found in difflib.get_close_matches(word, words, n=3, cutoff=0.7)))
    hint = (f"Close words in the names: {', '.join(close)}" if close else
            f"Some of the names: {', '.join(sorted(name for name in plain if name)[:5]) or 'none, the table is empty'}")
    return (f"no {' or '.join(columns)} name contains {text!r} (looked in {rows} rows). {hint}. This is about the "
            f"names in this table only: try another spelling, a short form or the whole table, and don't report it as "
            f"no budget or no spend")

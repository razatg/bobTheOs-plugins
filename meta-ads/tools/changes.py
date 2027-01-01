"""Changes to Meta ads as calls of Meta's own MCP tools: what `change-propose` and `change-apply` share.

A change is {tool, args, rationale}: any tool of Meta's that isn't clearly for reading, with Meta's own argument names.
Neither is listed here, because Meta changes them: each call is checked against what Meta's server says at that moment.
"$1.id" anywhere in the arguments is the id change 1 creates.

Bob's own rules are few: a change stays in the chat's ad account, leaves alone what the account excludes, and is not
sent when what it sets has moved since it was proposed. What to change is the agent's and the person's to decide.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from helpers.dates import today
from meta_ads import MetaError, is_read_tool, result_text, words
from report import ReportError, fetch

CREATES = frozenset({"create", "boost", "duplicate", "upload"})        # words of a tool that makes something new
ALTERS = frozenset({"update", "edit", "delete", "remove", "archive"})    # ... unless its name has one of these
AD_PARTS = frozenset({"campaign", "ad_set", "ad", "creative", "custom_audience", "ig_post"})   # what makes up ads
DELETES = frozenset({"delete", "remove", "clear", "reset"})
TURNS_ON = frozenset({"activate", "resume", "enable", "start", "launch"})
SETUP = {
    "campaign": ["id", "name", "effective_status", "bid_strategy", "daily_budget", "lifetime_budget"],
    "adset": ["id", "name", "campaign_id", "effective_status", "bid_strategy", "bid_amount", "daily_budget",
              "lifetime_budget"],
    "ad": ["id", "name", "adset_id", "campaign_id", "effective_status", "creative_id"]}
REFERENCE = re.compile(r"\$(\d+)\.id\b")
ACCOUNT = re.compile(r"^(ad_?)?account(_id)?s?$|^act(_id)?$")
ENTITY = re.compile(r"^(campaign|ad_?set|ad|entity)_ids?$")
ANY_ID = re.compile(r"(^|_)ids?$")
# ids of things that are not campaigns, ad sets or ads
OTHER = re.compile(r"(?:^|_)(page|pixel|app|application|creative|audience|video|image|instagram|ig|post|media|story|"
                   r"catalog|product|business|user|actor|conversation|dataset|event|form)s?_")
MONEY = re.compile(r"budget|bid|amount|cap|spend")
TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


class ChangeError(Exception):
    """The changes can't be proposed or made live as given; nothing was sent."""


def creates(tool: str) -> bool:
    """Whether a tool makes something new, by its name."""
    return bool(words(tool) & CREATES) and not words(tool) & ALTERS


def made(tool: str) -> str:
    """What a tool makes, by its name: ads_create_ad_set makes an ad_set."""
    return re.split("|".join(sorted(CREATES)), tool)[-1].strip("_")


def account_number(value: object) -> str:
    number = re.sub(r"^act_", "", str(value or "").strip()).replace("-", "")
    if not number.isdigit():
        raise ChangeError("no Meta ad account was handed to this run")
    return number


def given(value: str, rationale: str = "") -> list[dict]:
    """The changes: a JSON file or JSON, a list or {"changes": [...]}; or a table a script saved (CSV), one change
    a row: tool, args (JSON) and rationale, its other columns left out."""
    text = value.strip()
    try:
        found = _table(Path(text).expanduser()) if text.lower().endswith(".csv") else \
            json.loads(text if text.startswith(("[", "{")) else Path(text).expanduser().read_text())
    except (OSError, ValueError) as exc:
        raise ChangeError(f"--changes must be a JSON file, JSON or a CSV table: {exc}") from None
    found = found.get("changes") if isinstance(found, dict) else found
    if not isinstance(found, list) or not found:
        raise ChangeError('no changes given; each is {"tool": "ads_update_entity", "args": {...}, "rationale": "..."}')
    for number, item in enumerate(found, 1):
        if not isinstance(item, dict) or not isinstance(item.get("args"), dict) or not item.get("tool"):
            raise ChangeError(f"change {number} needs a tool and its args (an object)")
        unknown = sorted(set(item) - {"tool", "args", "rationale"})
        if unknown:
            raise ChangeError(f"change {number} has {', '.join(unknown)}; Meta's arguments go inside args")
    return [{"tool": str(item["tool"]), "args": item["args"], "rationale": str(item.get("rationale") or rationale)}
            for item in found]


def _table(path: Path) -> list[dict]:
    import csv

    with path.open(newline="", encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    if rows and not {"tool", "args"} <= set(rows[0]):
        raise ValueError("the table needs tool and args columns (args as JSON), and may have rationale")
    return [{"tool": row["tool"], "args": json.loads(row["args"] or "{}"),
             **({"rationale": row["rationale"]} if row.get("rationale") else {})} for row in rows]


# ---- checks, the same when proposing and when making live ------------------------------------------------

class Checker:
    """Checks changes against Meta's own list of arguments and the live account. It only reads."""

    def __init__(self, client, account: str, goals: dict):
        self.client, self.account = client, account
        self.excluded = {str(item) for item in goals.get("excluded_entities") or []}
        self.tools = client.tools()
        self.found: dict[str, dict | None] = {}
        self.trouble: dict[str, str] = {}

    def schema(self, tool: str) -> dict:
        return (self.tools.get(tool) or {}).get("inputSchema") or {}

    def with_account(self, tool: str, args: dict) -> dict:
        """The arguments with the chat's ad account filled in where the tool takes one."""
        names = [name for name in self.schema(tool).get("properties") or {}
                 if ACCOUNT.match(name) and not name.endswith("s") and name not in args]
        return {**dict.fromkeys(names, self.account), **args}

    def check(self, number: int, change: dict, changes: list[dict]) -> tuple[dict[str, dict], list[str]]:
        """The campaigns, ad sets and ads the change names, as they are now, and what stops it."""
        tool, args = change["tool"], change["args"]
        if tool not in self.tools:
            return {}, ["Meta's server has no such tool for the client's token"]
        if is_read_tool(self.tools[tool]):
            return {}, ["it only reads: run it with `call`"]
        problems = schema_errors(self.schema(tool), args)
        refers = references(args)
        problems += [f"${n}.id must be an earlier change that creates something" for n in refers
                     if not 1 <= n < number or not creates(changes[n - 1]["tool"])]
        accounts = _accounts(args)
        if any(value != self.account for value in accounts):
            problems.append(f"it names another ad account than the chat's ({self.account})")
        ids = entity_ids(args)
        if not (ids or refers or accounts):
            problems.append("nothing in it says which ad account it is for")
        problems += unchecked(tool, args)
        entities = {entity: row for entity in ids if (row := self.entity(entity))}
        problems += [f"{entity} is not a campaign, ad set or ad Bob can read in this ad account"
                     + (f" ({self.trouble[entity]})" if entity in self.trouble else "")
                     for entity in ids if entity not in entities]
        problems += [f"{row.get('name') or entity} is excluded by the account's rules" for entity, row in entities.items()
                     if self.excluded & {entity, str(row.get("campaign_id")), str(row.get("adset_id"))}]
        return entities, problems

    def entity(self, entity: str) -> dict | None:
        """One campaign, ad set or ad of this account as it is now; None when it isn't in it."""
        if entity not in self.found:
            self.found[entity] = next((row for level in SETUP for row in self._read(level, entity)), None)
        return self.found[entity]

    def _read(self, level: str, entity: str) -> list[dict]:
        args = {"ad_account_id": self.account, "level": level, "fields": SETUP[level], "object_ids": [entity]}
        required = self.schema("ads_get_ad_entities").get("required") or []
        if "time_range" in required:
            args["time_range"] = json.dumps({"since": today().isoformat(), "until": today().isoformat()})
        if "reporting_purpose" in required:
            args["reporting_purpose"] = ["metric_lookup"]
        try:
            rows, _ = fetch(self.client.answer, args)
        except (MetaError, ReportError) as exc:      # Meta may refuse an id of another level; found at none is refused
            self.trouble.setdefault(entity, str(exc)[:300])
            return []
        return [{"level": level, **{key: row.get(key) for key in SETUP[level]}} for row in rows
                if str(row.get("id")) == entity]


def schema_errors(schema: dict, args: dict) -> list[str]:
    """The arguments against Meta's own list: unknown or missing names, wrong types, values not in its choices."""
    known = schema.get("properties") or {}
    errors = [f"Meta needs {name}" for name in schema.get("required") or []
              if name not in args and name != "client_conversation_id"]
    for name, value in args.items():
        if name not in known:
            errors.append(f"Meta has no argument {name} (it takes {', '.join(sorted(known)) or 'none'})")
            continue
        if isinstance(value, str) and REFERENCE.search(value):
            continue
        types, choices = _types(known[name]), known[name].get("enum")
        if types and not any(_is(value, kind) for kind in types):
            errors.append(f"{name} must be {' or '.join(types)}, not {json.dumps(value)[:80]}")
        elif isinstance(choices, list) and value not in choices:
            errors.append(f"{name} must be one of {', '.join(map(str, choices))}, not {value!r}")
    return errors


def _types(spec: dict) -> list[str]:
    """The JSON types an argument takes; empty when Meta doesn't say plainly."""
    types: list[str] = []
    for option in spec.get("anyOf") or spec.get("oneOf") or [spec]:
        kind = option.get("type")
        if not kind:
            return []
        types += kind if isinstance(kind, list) else [kind]
    return types


def _is(value: object, kind: str) -> bool:
    if kind == "null":
        return value is None
    if isinstance(value, bool):
        return kind == "boolean"
    return isinstance(value, TYPES.get(kind, object))


def _parsed(value: object) -> object:
    """JSON written as text, read; anything else as it is."""
    if isinstance(value, str) and value.lstrip().startswith(("{", "[")):
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def _pairs(value: object):
    """Every (name, value) inside the arguments, however deep."""
    value = _parsed(value)
    if isinstance(value, dict):
        for key, inner in value.items():
            yield str(key), inner
            yield from _pairs(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _pairs(inner)


def _values(value: object) -> list[str]:
    value = _parsed(value)
    return [str(item).strip() for item in (value if isinstance(value, list) else [value]) if item not in (None, "")]


def _accounts(args: dict) -> list[str]:
    return [re.sub(r"^act_", "", item).replace("-", "") for key, value in _pairs(args) if ACCOUNT.match(key)
            for item in _values(value)]


def entity_ids(args: dict) -> list[str]:
    """The campaigns, ad sets and ads the arguments name. A top-level id Bob doesn't recognise counts as one, so it
    has to be found in the account."""
    named = [value for key, value in _pairs(args) if ENTITY.match(key)]
    named += [value for key, value in args.items()
              if ANY_ID.search(key) and not (ACCOUNT.match(key) or ENTITY.match(key) or OTHER.search(key))]
    return list(dict.fromkeys(item for value in named for item in _values(value) if not REFERENCE.search(item)))


def unchecked(tool: str, args: dict) -> list[str]:
    """Why Bob can't tell that what a call changes is the ad account's; empty when it can. It can for campaigns, ad sets
    and ads, which it looks up, and for what an earlier change of the same proposal makes. A new part of an ad may use a
    page, pixel or catalog, since Meta checks the account may; anything else may not touch one."""
    ids = {key: _values(value) for key, value in _pairs(args) if ANY_ID.search(key) and not ACCOUNT.match(key)}
    ours = {key for key, values in ids.items() if values and all(REFERENCE.fullmatch(value) for value in values)}
    others = {key: match.group(1) for key in ids if key not in ours and not ENTITY.match(key)
              and (match := OTHER.search(key))}
    if creates(tool):
        names = [] if made(tool) in AD_PARTS else sorted(others)
    else:
        names = sorted(key for key, thing in others.items() if any(word.startswith(thing) for word in words(tool)))
        if not (ours or entity_ids(args)):
            names = sorted(others) or ["what it changes"]
    return [f"Bob can't check that {name} is this ad account's, so it doesn't make this change: use Ads Manager"
            for name in names]


def references(args: dict) -> list[int]:
    return sorted({int(number) for number in REFERENCE.findall(json.dumps(args))})


def resolved(args: dict, made: dict[int, str], schema: dict) -> dict:
    """The arguments with each "$1.id" replaced by the id that change made."""
    def fill(value):
        if isinstance(value, str):
            return REFERENCE.sub(lambda match: made[int(match.group(1))], value)
        if isinstance(value, list):
            return [fill(item) for item in value]
        return {key: fill(item) for key, item in value.items()} if isinstance(value, dict) else value

    found = {}
    for name, value in args.items():
        found[name] = fill(value)
        types = _types((schema.get("properties") or {}).get(name) or {})
        if found[name] != value and "integer" in types and "string" not in types:
            found[name] = int(found[name])
    return found


def moved(change: dict, now: dict[str, dict]) -> list[str]:
    """What the change sets that is no longer as it was when it was proposed."""
    if creates(change["tool"]):
        return []
    names = {key for key, _ in _pairs(change["args"])}
    if words(change["tool"]) & TURNS_ON or "status" in names:
        names.add("effective_status")
    return [f"{before.get('name') or entity}: {key} was {before[key]} when proposed and is {now[entity].get(key)} now"
            for entity, before in (change.get("entities") or {}).items() if entity in now
            for key in sorted(names & set(before)) if str(before[key]) != str(now[entity].get(key))]


# ---- Meta's answer ---------------------------------------------------------------------------------------

def _data(answer: dict) -> dict:
    found = _parsed(result_text(answer))
    return found if isinstance(found, dict) else {}


def refusal(answer: dict) -> str:
    """Why Meta didn't make the change; empty when it did."""
    data = _data(answer)
    if answer.get("isError") or data.get("success") is False or data.get("error"):
        return f"Meta couldn't do that: {result_text(answer)[:1000]}"
    return ""


def made_id(tool: str, args: dict, answer: dict) -> str:
    """The id of what a tool made, at the top of Meta's answer or one level down: under the thing's own name
    (campaign_id), else a plain `id`, else the one id in the answer that wasn't sent. Empty when that isn't certain."""
    data = _data(answer)
    places = [data, *(value for value in data.values() if isinstance(value, dict))]
    ids = [(key, str(value)) for place in places for key, value in place.items()
           if ANY_ID.search(key) and not ACCOUNT.match(key) and str(value).isdigit()]
    thing = made(tool)
    for name in (f"{thing}_id", f"{thing.replace('_', '')}_id", "id"):
        found = [value for key, value in ids if key == name]
        if found:
            return found[0]
    sent = json.dumps(args)
    new = {value for _, value in ids if value not in sent}
    return new.pop() if len(new) == 1 else ""


# ---- the proposal ----------------------------------------------------------------------------------------

def propose(client, value: str, rationale: str, env: dict[str, str]) -> str:
    """Check the changes, leave the proposal for Bob to save (result.json) and return its page. It only reads."""
    account = account_number(env.get("BOB_RESOURCE_ID"))
    changes = given(value, rationale)
    checker = Checker(client, account, json.loads(env.get("BOB_GOALS") or "{}"))
    problems = []
    for number, change in enumerate(changes, 1):
        change["args"] = checker.with_account(change["tool"], change["args"])
        change["entities"], errors = checker.check(number, change, changes)
        problems += [f"#{number} {change['tool']}: {error}" for error in errors]
    if problems:
        raise ChangeError("nothing was saved; these could not go live:\n" + "\n".join(problems))
    title = f"Meta Ads: {len(changes)} change{'s' if len(changes) > 1 else ''}"
    body = page(title, account, changes, checker)
    if env.get("BOB_RESULT_DIR"):
        (Path(env["BOB_RESULT_DIR"]) / "result.json").write_text(json.dumps(
            {"kind": "proposal", "title": title, "body": body, "files": [],
             "proposal": {"kind": "change", "ad_account_id": account, "changes": changes}}))
    return body


def spends(change: dict) -> bool:
    return bool(words(change["tool"]) & TURNS_ON) or any(
        "status" in key and str(value).upper() in ("ACTIVE", "ENABLED") for key, value in _pairs(change["args"]))


def what(change: dict) -> str:
    """A change in a few words: `create ad set Pune Christmas in Bike Pune`."""
    names = ", ".join(str(row.get("name") or entity) for entity, row in (change.get("entities") or {}).items())
    words = change["tool"].removeprefix("ads_").replace("_", " ")
    if creates(change["tool"]):
        return " ".join(filter(None, [words, str(change["args"].get("name") or ""), names and f"in {names}"]))
    return f"{words} {names or 'what an earlier change makes'}"


def page(title: str, account: str, changes: list[dict], checker: Checker) -> str:
    live = [f"#{number} {what(change)}" for number, change in enumerate(changes, 1) if spends(change)]
    gone = [f"#{number} {what(change)}" for number, change in enumerate(changes, 1) if words(change["tool"]) & DELETES]
    parts = [f"{title} in ad account {account}, sent one at a time in this order.",
             f"Turned on, so it can spend as soon as it goes live: {'; '.join(live)}." if live else
             "Nothing here is set to turn on.",
             *([f"DELETES, which may not be undone: {'; '.join(gone)}."] if gone else []),
             "The arguments fit Meta's own list, and the values now were read from the account. Meta has no test mode "
             "here: it checks the change itself only when it is sent."]
    for number, change in enumerate(changes, 1):
        described = checker.schema(change["tool"]).get("properties") or {}
        parts.append(f"**#{number} {what(change)}** (`{change['tool']}`)")
        if change["rationale"]:
            parts.append(f"Why: {change['rationale']}")
        parts.append(table([{"name": name, "value": value if isinstance(value, str) else json.dumps(value, ensure_ascii=False),
                             "note": _unit(name, value, described)} for name, value in change["args"].items()],
                           {"name": "Argument", "value": "New value", "note": "What Meta says about a money value"}))
        parts += [f"Now, {row['level']} {entity}: " + ", ".join(
            f"{key} {value}" for key, value in row.items() if value not in (None, "") and key not in ("id", "level"))
            for entity, row in change["entities"].items()]
    return "\n\n".join(parts)


def _unit(name: str, value: object, described: dict) -> str:
    """Meta's own words where money is set, so its unit (rupees or paise) is on the page the person approves."""
    if not any(MONEY.search(key) for key in (name, *(key for key, _ in _pairs(value)))):
        return ""
    return str((described.get(name) or {}).get("description") or "Meta doesn't say the unit")[:400]


def table(rows: list[dict], columns: dict[str, str]) -> str:
    def cell(value: object) -> str:
        return "" if value is None else str(value).replace("|", "/").replace("\n", " ")
    return "\n".join(["| " + " | ".join(columns.values()) + " |", "|" + "---|" * len(columns),
                      *("| " + " | ".join(cell(row.get(field)) for field in columns) + " |" for row in rows)])

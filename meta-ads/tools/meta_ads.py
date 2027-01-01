"""Meta ads through Meta's Ads MCP server (https://mcp.facebook.com/ads): reading, and proposing changes.

Commands (run by Bob with the plugin's token as META_ACCESS_TOKEN):
  accounts                          the ad accounts the token can see
  report --level L --period P [--vs previous] [--by day] [--breakdown publisher_platform] [--args '{...}']
                                    numbers, prepared the same way every time (tools/report.py); the account
                                    is this resource's (BOB_RESOURCE_ID) unless --account names another
  tools [--changes] [--tool NAMES]  every tool Meta's server has, and whether it reads or changes; NAMES' arguments
  call TOOL --args '{"k": "v"}'     run one reading tool
  change-propose --changes FILE     calls of the tools that make changes, as a proposal to approve (changes.py)

No list of Meta's tools is kept here, so one Meta adds works as it is. A tool is taken to read only when Meta labels it
so or its name says so, and never when its name has a word for a change (is_read_tool). Everything else is a change: it
is called only by `python -m apply change`, which Bob runs once a person approved the exact proposal. The token never
leaves this process except to Meta.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import string
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

SERVER = "https://mcp.facebook.com/ads"
PROTOCOL = "2025-06-18"
TIMEOUT = 120
PRINT_LIMIT = 15000
READ_WORDS = frozenset({"get", "list", "read", "check", "search", "insights"})
WRITE_WORDS = frozenset("""create update edit activate deactivate pause resume delete remove boost set add upload duplicate
    archive unarchive publish unpublish send apply copy manage manager replace cancel enable disable start stop end run
    launch submit share invite grant revoke assign approve reject import sync write upsert rename move toggle schedule
    reset merge restore clear connect disconnect block unblock exclude include append mark refresh hide unhide swap
    trigger generate process fix modify save put patch""".split())
THINGS = (("ad_set", "adset"), ("product_set", "productset"))     # here "set" is a thing, not a change
REFUSED = frozenset({-32600, -32601, -32602})   # JSON-RPC: the request itself was wrong, so nothing was done
TOKEN_HELP = ("Your Admin needs to enter a new Meta system-user token (Employee role, "
              "ads_mcp_management with ads_read, or with ads_management to make changes) on the client's PLUGINS → meta-ads → CONNECTION.")


class MetaError(Exception):
    """A problem to tell the person in plain words."""


class UnclearError(MetaError):
    """Meta gave no clear answer: a change may or may not have been made."""


def words(name: str) -> set[str]:
    """The words of a tool's name."""
    name = name.lower()
    for written, thing in THINGS:
        name = name.replace(written, thing)
    return set(name.split("_"))


def is_read_tool(tool: dict) -> bool:
    """Whether a tool, as Meta's server describes it, only reads. Not sure means no: then it needs an approval."""
    said = words(str(tool.get("name", "")))
    if said & WRITE_WORDS:
        return False
    label = (tool.get("annotations") or {}).get("readOnlyHint")
    return label if isinstance(label, bool) else bool(said & READ_WORDS)


class MetaAds:
    """A minimal MCP client over HTTP: initialize once, then JSON-RPC requests in one session."""

    def __init__(self, token: str, transport: httpx.BaseTransport | None = None, server: str = SERVER):
        if not token.strip():
            raise MetaError("meta-ads is not connected for this client. " + TOKEN_HELP)
        self.server = server
        self.http = httpx.Client(timeout=TIMEOUT, transport=transport, headers={
            "Authorization": f"Bearer {token.strip()}", "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream", "User-Agent": "bob-meta-ads/1"})
        self.session = ""
        self.next_id = 0
        self.offered: dict[str, dict] | None = None
        # Meta asks for one id per conversation on every tool call; a run is Bob's unit, so one per run.
        self.conversation = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(20))

    def close(self) -> None:
        self.http.close()

    def start(self) -> None:
        self._request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                     "clientInfo": {"name": "bob-meta-ads", "version": "1"}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def tools(self) -> dict[str, dict]:
        """Every tool Meta's server has now, by name."""
        if self.offered is None:
            found, cursor = {}, None
            while True:
                page = self._request("tools/list", {"cursor": cursor} if cursor else {})
                found.update({str(tool.get("name", "")): tool for tool in page.get("tools", [])})
                cursor = page.get("nextCursor")
                if not cursor:
                    break
            self.offered = found
        return self.offered

    def call(self, name: str, arguments: dict) -> dict:
        """Run the reading tool the agent named, as Meta's server describes it now."""
        if name in self.tools() and not is_read_tool(self.tools()[name]):
            raise MetaError(_makes_a_change(name))
        return self._offered(name, arguments)

    def change(self, name: str, arguments: dict) -> dict:
        """Call a tool that makes a change. Only apply/ does, with an approved proposal."""
        return self._offered(name, arguments)

    def _offered(self, name: str, arguments: dict) -> dict:
        if name not in self.tools():
            raise MetaError(f"Meta's server has no tool {name or '(none named)'} for this token; `tools` lists what it has.")
        return self._call(name, arguments)

    def read(self, name: str, arguments: dict) -> dict:
        """One of the reading tools this plugin's own code uses."""
        if not is_read_tool({"name": name}):
            raise MetaError(_makes_a_change(name))
        return self._call(name, arguments)

    def _call(self, name: str, arguments: dict) -> dict:
        arguments = {**arguments, "client_conversation_id": arguments.get("client_conversation_id") or self.conversation}
        return self._request("tools/call", {"name": name, "arguments": arguments})

    def answer(self, name: str, arguments: dict) -> dict:
        """A reading tool's answer as data (its structured content, else its text parsed as JSON)."""
        result = self.read(name, arguments)
        if result.get("isError"):
            raise MetaError(f"Meta couldn't do that: {result_text(result)[:2000]}")
        if isinstance(result.get("structuredContent"), dict):
            return result["structuredContent"]
        try:
            return json.loads(result_text(result))
        except ValueError as exc:
            raise MetaError(f"Meta's answer to {name} wasn't data Bob could read") from exc

    def _request(self, method: str, params: dict) -> dict:
        self.next_id += 1
        reply = self._post({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params})
        message = _matching(reply, self.next_id)
        if "error" in message:
            error = message["error"]
            kind = MetaError if error.get("code") in REFUSED else UnclearError
            raise kind(f"Meta refused {method}: {error.get('message', error)}")
        return message.get("result") or {}

    def _post(self, body: dict) -> httpx.Response:
        headers = {"Mcp-Session-Id": self.session} if self.session else {}
        if self.session:
            headers["MCP-Protocol-Version"] = PROTOCOL
        try:
            reply = self.http.post(self.server, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise UnclearError(f"Couldn't reach Meta ({type(exc).__name__}). Try again in a minute.") from exc
        if reply.status_code in (401, 403):
            raise MetaError(f"Meta refused the token ({_refusal(reply)}). " + TOKEN_HELP)
        if reply.status_code == 429:
            raise MetaError("Meta's rate limit was reached. Wait a few minutes and ask again.")
        if reply.status_code >= 400:
            kind = UnclearError if reply.status_code >= 500 or reply.status_code == 408 else MetaError
            raise kind(f"Meta answered {reply.status_code}: {reply.text[:300]}")
        self.session = reply.headers.get("mcp-session-id", self.session)
        return reply


def _makes_a_change(name: str) -> str:
    return (f"{name} isn't clearly a reading tool, so it needs an approval: put it in `change-propose`; it goes live once "
            "the person approves it.")


def _tools(client: MetaAds, args: argparse.Namespace) -> str:
    """One line for every tool, never cut short, with all their arguments in a file; or the named tools in full."""
    offered = client.tools()
    names = [name.strip() for name in args.tool.split(",") if name.strip()]
    missing = [name for name in names if name not in offered]
    if missing:
        raise MetaError(f"Meta's server has no tool {', '.join(missing)} for this token; `tools` lists what it has.")
    listed = [{"name": name, "kind": "reads" if is_read_tool(tool) else "changes",
               "description": tool.get("description", ""), "arguments": tool.get("inputSchema", {})}
              for name, tool in offered.items() if (name in names if names else not (args.changes and is_read_tool(tool)))]
    full = json.dumps(listed, indent=1, ensure_ascii=False)
    if names:
        return show(full, "tools")
    path = save(full, "tools")
    lines = [f"- {tool['name']} ({tool['kind']}): {' '.join(str(tool['description']).split())[:140]}" for tool in listed]
    return "\n".join([f"{len(listed)} tools. `reads` run with `call`; `changes` go through `change-propose`.", *lines, "",
                      f"Arguments: `tools --tool <name>[,<name>]`, or all of them in {path}"])


def _refusal(reply: httpx.Response) -> str:
    """Meta's own reason for refusing ("Missing Permissions", "restricted to certain users", …), else a guess."""
    try:
        body = reply.json()
    except ValueError:
        body = {}
    error = body.get("error") if isinstance(body, dict) else None
    reason = (error.get("message") if isinstance(error, dict) else error) or \
        (body.get("title") if isinstance(body, dict) else None) or "expired, revoked, or missing a permission"
    return re.sub(r"EAA[A-Za-z0-9]+", "<token>", str(reason))[:300]


def _matching(reply: httpx.Response, request_id: int) -> dict:
    """The JSON-RPC message answering request_id, from a JSON body or an event stream."""
    if "text/event-stream" in reply.headers.get("content-type", ""):
        messages = []
        for line in reply.text.splitlines():
            if line.startswith("data:"):
                try:
                    messages.append(json.loads(line[5:].strip()))
                except ValueError:
                    continue
    else:
        try:
            body = reply.json()
        except ValueError as exc:
            raise UnclearError("Meta sent an answer Bob couldn't read.") from exc
        messages = body if isinstance(body, list) else [body]
    for message in messages:
        if isinstance(message, dict) and message.get("id") == request_id:
            return message
    raise UnclearError("Meta sent no answer to the request.")


def result_text(result: dict) -> str:
    """A tool result as text: its structured content as JSON when given, else its text parts."""
    if result.get("structuredContent") is not None:
        return json.dumps(result["structuredContent"], indent=1, ensure_ascii=False)
    parts = [str(part.get("text", "")) for part in result.get("content", []) if part.get("type") == "text"]
    return "\n".join(parts)


def show(text: str, label: str) -> str:
    """Every answer is saved to the run's output folder, so it is read from the file, never copied by hand; it is
    printed in full when short, and its start when long."""
    path = save(text, label)
    if len(text) <= PRINT_LIMIT:
        return f"{text}\n\n(saved: {path})"
    return f"{text[:PRINT_LIMIT]}\n… (cut at {PRINT_LIMIT} characters; the whole answer is in {path})"


def save(text: str, label: str) -> Path:
    folder = Path(os.environ.get("BOB_OUTPUT_DIR") or ".")
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    path = folder / f"meta-{re.sub(r'[^a-z0-9_-]', '-', label.lower())}-{stamp}.json"
    path.write_text(text)
    return path


def _arguments(raw: str) -> dict:
    try:
        value = json.loads(raw or "{}")
    except ValueError as exc:
        raise MetaError(f"--args must be JSON, e.g. '{{\"date_preset\": \"last_7d\"}}': {exc}") from exc
    if not isinstance(value, dict):
        raise MetaError("--args must be a JSON object: {\"name\": value, ...}")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="meta_ads", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("accounts")
    tools = sub.add_parser("tools", help="every tool Meta's server has, and whether it reads or changes")
    tools.add_argument("--changes", action="store_true", help="only the tools that make changes")
    tools.add_argument("--tool", default="", help="these tools' arguments in full: names, comma separated")
    call = sub.add_parser("call")
    call.add_argument("name", nargs="?", default="", help="the reading tool, or give it as --tool")
    call.add_argument("--tool", default="", help="the reading tool's name")
    call.add_argument("--args", default="{}", help="its arguments, as JSON")
    propose = sub.add_parser("change-propose", help="save changes as a proposal to approve; it changes nothing on Meta")
    propose.add_argument("--changes", required=True, help="a JSON file or JSON: [{tool, args, rationale}, ...]")
    propose.add_argument("--rationale", default="", help="why, for changes that carry no rationale of their own")
    script = sub.add_parser("script", help="run a script on the saved reports; shows the tables that pass the checks")
    script.add_argument("--file", required=True, help="the script, a .py file, or one of the plugin's examples")
    report = sub.add_parser("report", help="numbers for a period, prepared and checked the same way every time")
    report.add_argument("--account", default="", help="ad account id; defaults to this resource's own id")
    report.add_argument("--level", default="campaign", help="ad_account, campaign, adset or ad")
    report.add_argument("--period", default="", help="a Bob period: 'last week', 'yesterday', 'wow', 'mtd', a date")
    report.add_argument("--from", dest="start", default="", help="YYYY-MM-DD (with --to), instead of --period")
    report.add_argument("--to", dest="end", default="", help="YYYY-MM-DD")
    report.add_argument("--vs", default="", help="compare with: previous, a Bob period, or FROM..TO")
    report.add_argument("--by", default="total", help="total, day or week")
    report.add_argument("--breakdown", default="", help="publisher_platform or platform_position")
    report.add_argument("--campaign", default="", help="only these campaigns: ids, comma separated")
    report.add_argument("--args", dest="meta_args", default="{}",
                        help="any of Meta's own ads_get_ad_entities arguments as JSON; extra fields are added")
    return parser


def _report(client: MetaAds, args: argparse.Namespace) -> str:
    import report

    def answer(name: str, arguments: dict) -> dict:
        try:
            return client.answer(name, arguments)
        except MetaError as exc:          # the report decides what a failed call means (e.g. a check it skips)
            raise report.ReportError(str(exc)) from None

    try:
        return report.run_report(answer, args.account or os.environ.get("BOB_RESOURCE_ID", ""), args.level,
                                 period=args.period, start=args.start, end=args.end, vs=args.vs, by=args.by,
                                 breakdown=args.breakdown, campaign=args.campaign, extra=_arguments(args.meta_args),
                                 settings=report.account_settings(dict(os.environ)))
    except report.ReportError as exc:
        raise MetaError(str(exc)) from None


def _propose(client: MetaAds, args: argparse.Namespace) -> str:
    import changes

    try:
        return changes.propose(client, args.changes, args.rationale, dict(os.environ))
    except changes.ChangeError as exc:
        raise MetaError(str(exc)) from None


def _more_pages(text: str, result: dict) -> str:
    """A one-page answer that has more pages says so: `call` never follows them, `report` does."""
    body = result.get("structuredContent") if isinstance(result.get("structuredContent"), dict) else {}
    cursor = (body.get("pagination") or {}).get("next_cursor") if isinstance(body, dict) else None
    if not cursor:
        return text
    return (f"{text}\n\nMORE PAGES: this is one page of Meta's answer. For totals use `report`; to read the next "
            f"page run the same call with \"cursor\": \"{cursor}\" added to --args.")


def run(argv: list[str], transport: httpx.BaseTransport | None = None) -> tuple[int, str]:
    args = _parser().parse_args(argv)
    client = None
    try:
        if args.command == "call":
            args.tool = args.tool or args.name
            if words(args.tool) & WRITE_WORDS:
                raise MetaError(_makes_a_change(args.tool))
        arguments = _arguments(args.args) if args.command == "call" else {}
        client = MetaAds(os.environ.get("META_ACCESS_TOKEN", ""), transport=transport)
        client.start()
        if args.command == "tools":
            return 0, _tools(client, args)
        if args.command == "change-propose":
            return 0, _propose(client, args)
        if args.command == "report":
            return 0, _report(client, args)
        result = client.read("ads_get_ad_accounts", {}) if args.command == "accounts" else client.call(args.tool, arguments)
        text = result_text(result)
        if result.get("isError"):
            return 1, f"Meta couldn't do that: {text[:2000]}"
        return 0, _more_pages(show(text, args.tool if args.command == "call" else "accounts"), result)
    except MetaError as exc:
        return 1, str(exc)
    finally:
        if client:
            client.close()


def main() -> int:
    if sys.argv[1:2] == ["script"]:               # needs no token and no network
        from meta.run import main as run_script

        return run_script(_parser().parse_args(sys.argv[1:]).file)
    code, text = run(sys.argv[1:])
    print(text, file=sys.stdout if code == 0 else sys.stderr)
    return code

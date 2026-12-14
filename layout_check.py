"""Check a plugin folder against BUILDING.md ("The folder: what goes where"): the layout and names this repository accepts.

    python3 layout_check.py <folder>

It reads files only; it runs nothing in the folder. Bob's own check (the contract) is separate and stops at
its first problem; this one lists every problem at once. Exit 1 if any ✗.
"""

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent

TOP_FILES = {"package.yaml", "README.md", "CHANGELOG.md", "AGENTS.md", "run.py", "pyproject.toml",
             "uv.lock", "__init__.py", ".gitignore"}
TOP_DIRS = {"tools", "skills", "tests", "knowledge", "apply"}
CAPITAL_PAGES = {"README.md", "CHANGELOG.md", "AGENTS.md", "SKILL.md"}
LEFTOVERS = {".venv", "venv", "__pycache__", "build", "dist", ".pytest_cache", ".mypy_cache", ".ruff_cache",
             ".DS_Store", ".ipynb_checkpoints", "node_modules"}
DATA_DIRS = {"data", "datasets", "output", "outputs", "results", "reports", "exports", "_reference"}
DATA_EXT = {".xlsx", ".xls", ".xlsm", ".parquet", ".feather", ".pkl", ".pickle", ".db", ".sqlite", ".zip",
            ".gz", ".tar", ".pdf", ".pptx", ".docx", ".png", ".jpg", ".jpeg"}
SECRET_NAMES = re.compile(r"(^\.env(\..*)?$|\.pem$|\.p12$|\.key$|^id_rsa|credentials.*\.json$|"
                          r"service[-_]?account.*\.json$|token.*\.json$|secrets?\.(json|ya?ml)$)", re.I)
# A version or a date as a word in a name, "final", "old" or "backup" as its last word, or a duplicate's name.
VERSIONED = re.compile(r"((^|[-_ ])(v\d+|\d{4}-\d{2}-\d{2}|\d{8})([-_ ]|$)|[-_ ](final|old|backup)$"
                       r"| copy$|^copy of |\(\d+\)$)", re.I)
MACHINE_PATH = re.compile(r"(/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|[A-Z]:\\\\?Users\\)")
TEXT_EXT = {".md", ".py", ".yaml", ".yml", ".toml", ".json", ".cfg", ".txt", ".sql", ".csv", ".ini"}
PLUGIN_NAME = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
DASHED = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SNAKE = re.compile(r"^[a-z_][a-z0-9_]*$")
MAX_BYTES = 1_000_000


class Report:
    def __init__(self):
        self.bad, self.warn = [], []

    def x(self, msg):
        self.bad.append(msg)

    def w(self, msg):
        self.warn.append(msg)


def files_under(root):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if any(part in {".git"} for part in rel.parts):
            continue
        yield p, rel


def top_field(text, field):
    m = re.search(rf"^{field}:\s*([^\s#]+)", text, re.M)
    return m.group(1).strip("'\"") if m else None


def command_names(text):
    m = re.search(r"^commands:\s*(?:#.*)?\n((?:[ \t]+.*\n|\s*\n)*)", text + "\n", re.M)
    if not m:
        return []
    block = m.group(1)
    indents = [len(l) - len(l.lstrip()) for l in block.splitlines() if l.strip() and not l.strip().startswith("#")]
    if not indents:
        return []
    first = min(indents)
    return re.findall(rf"^ {{{first}}}([^\s:#][^:]*):", block, re.M)


def check(folder: Path) -> Report:
    r = Report()
    folder = folder.resolve()
    if not folder.is_dir():
        r.x(f"{folder} is not a folder")
        return r

    # The plugin's name: folder, package.yaml, tag.
    pkg = folder / "package.yaml"
    pkg_text = pkg.read_text(errors="replace") if pkg.is_file() else ""
    name = top_field(pkg_text, "name") if pkg_text else None
    if not PLUGIN_NAME.match(folder.name) or folder.name.endswith("-"):
        suggestion = re.sub(r"[^a-z0-9]+", "-", folder.name.lower()).strip("-")
        r.x(f"folder name '{folder.name}': lowercase letters, digits and dashes only, e.g. '{suggestion}'")
    if not pkg_text:
        r.x("no package.yaml: write it from Bob's contract (contract/ver_1.2.md), starting from contract/template")
    elif name != folder.name:
        r.x(f"package.yaml name '{name}' must equal the folder's name '{folder.name}'")

    # Required files.
    for f, why in [("README.md", "what it does, for a person"),
                   ("CHANGELOG.md", "'## <version>' for each release")]:
        if not (folder / f).is_file():
            r.x(f"no {f} ({why})")
    if not (folder / "run.py").is_file():
        r.w("no run.py: its commands should run as 'python run.py <command>'")
    if (folder / "pyproject.toml").is_file() and not (folder / "uv.lock").is_file():
        r.w("pyproject.toml without uv.lock: pin its libraries (uv lock)")

    # The top of the folder.
    for p in sorted(folder.iterdir()):
        n = p.name
        if n in {".git", ".github"} and p.is_dir():
            continue
        if n in LEFTOVERS or n.endswith(".egg-info"):
            continue  # reported below with every other leftover
        if p.is_dir():
            if n.lower() in DATA_DIRS:
                continue  # reported below
            if n.startswith("."):
                hint = "skills go in skills/<plugin>-<topic>/" if "skill" in str(list(p.rglob("*"))).lower() else "remove it"
                r.x(f"hidden folder {n}/: {hint}")
            elif n not in TOP_DIRS:
                r.w(f"folder {n}/ at the top: code and configs go in tools/ (BUILDING.md, 'Where your things go')")
        else:
            if n in TOP_FILES:
                continue
            if n in {"setup.cfg", "setup.py", "requirements.txt", "Pipfile", "poetry.lock"}:
                r.x(f"{n}: its libraries go in pyproject.toml [project] dependencies, pinned, with uv.lock")
            elif n.endswith(".md"):
                r.x(f"{n} at the top: business pages go in knowledge/{dashed(n[:-3])}.md (and knowledge: in "
                    f"package.yaml); install and usage in README.md; rules for the agent in AGENTS.md")
            elif n.startswith("."):
                if n != ".DS_Store" and not SECRET_NAMES.search(n):  # those are reported below
                    r.x(f"hidden file {n}: remove it")
            else:
                r.w(f"file {n} at the top: only {', '.join(sorted(TOP_FILES))}")

    # Skills.
    skills = folder / "skills"
    skill_dirs = sorted(d for d in skills.iterdir() if d.is_dir()) if skills.is_dir() else []
    if not any((d / "SKILL.md").is_file() for d in skill_dirs):
        r.x("no skills/<plugin>-<topic>/SKILL.md: at least one skill is required")
    for d in skill_dirs:
        s = d / "SKILL.md"
        if not s.is_file():
            r.x(f"skills/{d.name}/ has no SKILL.md")
            continue
        if not DASHED.match(d.name):
            r.x(f"skill folder skills/{d.name}/: lowercase with dashes")
        elif name and not (d.name == name or d.name.startswith(name + "-")):
            r.w(f"skill skills/{d.name}/: call it '{name}-<topic>'")
        text = s.read_text(errors="replace")
        fm = re.match(r"^---\n(.*?)\n---", text, re.S)
        if not fm or not re.search(r"^description:\s*\S", fm.group(1), re.M):
            r.x(f"skills/{d.name}/SKILL.md: frontmatter needs a description (when to use it)")
        elif (m := re.search(r"^name:\s*(\S+)", fm.group(1), re.M)) and m.group(1).strip("'\"") != d.name:
            r.x(f"skills/{d.name}/SKILL.md: frontmatter name '{m.group(1)}' must equal its folder's name")

    # Commands.
    for c in command_names(pkg_text):
        if not DASHED.match(c):
            r.x(f"command '{c}': lowercase verbs with dashes")

    # Tests.
    tests = folder / "tests"
    if not tests.is_dir() or not list(tests.glob("test_*.py")):
        r.x("no tests/test_*.py: a test that runs with no keys and no network, on made-up fixtures")

    # Every file: leftovers, data, secrets, names, machine paths.
    reported_dirs = set()
    for p, rel in files_under(folder):
        parts = rel.parts
        if parts[0] == ".github":
            continue
        top = parts[0]
        leftover = next((x for x in parts if x in LEFTOVERS or x.endswith(".egg-info")), None)
        if leftover:
            key = rel.parts[: parts.index(leftover) + 1]
            if key not in reported_dirs:
                reported_dirs.add(key)
                r.x(f"{Path(*key)}: build or tool leftover, remove it")
            continue
        datadir = next((x for x in parts if x.lower() in DATA_DIRS), None)
        if datadir and not (len(parts) > 1 and parts[0] == "tests" and parts[1] == "fixtures"):
            key = rel.parts[: parts.index(datadir) + 1]
            if key not in reported_dirs:
                reported_dirs.add(key)
                count = sum(1 for q in (folder / Path(*key)).rglob("*") if q.is_file())
                r.x(f"{Path(*key)}/ ({count} files): real data and outputs never go in the folder; files a client "
                    f"keeps are inputs: in package.yaml, a run writes to BOB_DATA_DIR, tests use tests/fixtures/")
            continue
        if any(x.startswith(".") and x not in {".gitignore", ".DS_Store"} for x in parts[1:]):
            continue  # inside a hidden folder already reported
        if top.startswith(".") and p.is_file() and len(parts) > 1:
            continue
        n = p.name
        if n == ".DS_Store":
            if "DS_Store" not in reported_dirs:
                reported_dirs.add("DS_Store")
                r.x(".DS_Store files: remove them")
            continue
        if SECRET_NAMES.search(n):
            r.x(f"{rel}: looks like a key or credentials file; keys go in secrets: or sign_in:, never the folder")
        if " " in str(rel) or not str(rel).isascii():
            r.x(f"'{rel}': no spaces or non-ASCII characters in names")
        stem = n.split(".")[0] if p.is_file() else n
        if VERSIONED.search(re.sub(r"[_ ]+", lambda m: m.group(0)[0], stem).strip()):
            r.w(f"{rel}: no 'final', 'copy', versions or dates in names; CHANGELOG and tags carry versions")
        if not p.is_file():
            if top in {"tools", "apply"} and not SNAKE.match(n):
                r.x(f"{rel}/: code folders are snake_case")
            continue
        size = p.stat().st_size
        if p.suffix.lower() in DATA_EXT and top != "tests":
            r.x(f"{rel}: a data or document file; real data never goes in the folder")
        elif size > MAX_BYTES:
            r.x(f"{rel}: {size // 1000:,} KB; files over 1 MB don't belong here (fixtures are small and made up)")
        if p.suffix == ".py" and top in {"tools", "apply", "tests"} and not SNAKE.match(p.stem):
            r.x(f"{rel}: Python files are snake_case")
        if p.suffix == ".md" and n not in CAPITAL_PAGES and len(parts) > 1 and top != "tests" \
                and not DASHED.match(p.stem.lstrip("_")):
            r.w(f"{rel}: pages are lowercase-with-dashes.md, e.g. {dashed(p.stem)}.md")
        if p.suffix.lower() in TEXT_EXT and size <= MAX_BYTES:
            text = p.read_text(errors="replace")
            m = MACHINE_PATH.search(text)
            if m:
                line = text[: m.start()].count("\n") + 1
                r.x(f"{rel}:{line}: a path from someone's machine ({m.group(0)}...); say where the file comes "
                    f"from in words, or as an inputs: name")

    # This repository: the check list and the README table.
    if folder.parent == REPO:
        wf = REPO / ".github" / "workflows" / "bob.yml"
        if wf.is_file() and not re.search(rf"[\[\s,]{re.escape(folder.name)}[\],\s]", wf.read_text()):
            r.w(f"not in the folder list of .github/workflows/bob.yml: GitHub never checks it")
        readme = REPO / "README.md"
        if readme.is_file() and f"`{folder.name}/`" not in readme.read_text():
            r.w(f"not in the table in README.md")
    return r


def dashed(s):
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", s)
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "page"


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip())
        return 2
    folder = Path(argv[1])
    r = check(folder)
    print(f"Layout check (BUILDING.md): {folder}")
    for m in r.bad:
        print(f"  ✗ {m}")
    for m in r.warn:
        print(f"  ⚠ {m}")
    if r.bad:
        print(f"{len(r.bad)} to fix, {len(r.warn)} to fix or explain.")
        return 1
    print("Layout ok." + (f" {len(r.warn)} to fix or explain." if r.warn else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

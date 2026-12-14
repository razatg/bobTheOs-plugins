# Bringing a plugin to Bob

**If it works for you with Claude or Codex, it will work in Bob.** Bob runs your plugin the same way your own
Claude or Codex does: it reads your skill, runs your commands and reads what they print. So build and test it
the way you already work, on your machine, with your agent. When it answers your questions well there, it is
ready for Bob.

## 1. Make it work with your own Claude or Codex

Build it in a folder here (`tiktok-ads/`), the way you normally would: a skill that says when to use it, and
scripts your agent runs. Use it for real questions until the answers are right.

## 2. Make it a Bob plugin

Do this in Claude Code or Codex, not a normal chat: the agent has to download the rules and the check, move files
and run the check until it passes, which a chat with an attached zip can't do. Nothing needs cloning.

1. **Open your folder in your agent.** In the Claude desktop app: the Code tab, then choose your plugin's folder.
   Or start `claude` or `codex` in a terminal inside it. A zip: unzip it first and open the folder.
2. **Paste the words below**, as they are.
3. **Read its report.** It says what it moved, what it deleted, which keys and data files the plugin needs, and
   what it couldn't decide. Answer those (see "What only you can decide" below) and let it finish.
4. **Check it yourself:** `python3 ~/.bob-kit/layout_check.py .` in your folder shows no ✗.

The words to paste:

```text
Make this folder a Bob plugin for razatg/bobTheOs-plugins.

First download the rules, the check and Bob's contract, outside this folder:

mkdir -p ~/.bob-kit
curl -fsSo ~/.bob-kit/BUILDING.md https://raw.githubusercontent.com/razatg/bobTheOs-plugins/main/BUILDING.md
curl -fsSo ~/.bob-kit/layout_check.py https://raw.githubusercontent.com/razatg/bobTheOs-plugins/main/layout_check.py
curl -fsSo ~/.bob-kit/contract.md https://raw.githubusercontent.com/razatg/bobTheOs/main/contract/ver_1.2.md

Follow ~/.bob-kit/BUILDING.md (the section "The folder: what goes where") for the layout and names, and
~/.bob-kit/contract.md for package.yaml, starting from Bob's template:
https://github.com/razatg/bobTheOs/tree/main/contract/template

Move and rename files; keep my code's logic and my skills' instructions as they are, only fixing paths and
names that the move breaks. Delete real data and outputs from the folder (don't commit them anywhere) and
replace them in the tests with small made-up fixtures. Rename the folder to the plugin's name if it isn't.

Then run python3 ~/.bob-kit/layout_check.py <this folder> and the plugin's own test, and repeat until there
is no ✗. Don't copy anything from ~/.bob-kit into the plugin.

Finish with: what you moved, what you deleted, which keys and data files the plugin needs, and anything you
couldn't decide.
```

Your agent puts everything where [the folder section](#the-folder-what-goes-where-and-what-its-called) below
says, under the names it gives, adds what Bob needs (`package.yaml`, a test, a README and a CHANGELOG) and
checks it. You don't need to learn the contract or the layout.

**A folder a team sends you:** unzip it into this repository (`bobTheOs-plugins/supply-funnel/`), open a Claude Code
session in it and paste the same words. Bob's own check runs on GitHub when you push, and in Bob when the plugin
is submitted.

**What only you can decide:**
- **Keys.** Never put a key, token or password in the folder. Your agent lists which keys the plugin needs; the
  people who own them send them to your Bob Admin, never in a chat.
- **Real data.** No client names, account ids or real numbers in the folder. Tests use made-up data.
- **What calls out.** Your agent marks each command that calls the platform (`needs: network`). Bob runs those
  where the keys are; the others work on the pulled files alone, so they can also run on the computer of
  someone using Bob from their own Claude or Codex. Check it marked every command that reaches the internet.
- **Changes.** If it changes anything on a platform (a budget, a bid, a post), say so to your agent: in Bob,
  changes go live only after a person approves the exact proposal.

## 3. Release it

Tell your agent:

> Add tiktok-ads to the folder list in `.github/workflows/bob.yml` and to the table in `README.md`, commit it,
> tag the commit `tiktok-ads/v1`, and push the commit and the tag.

What each part is for:

- **The folder list in `.github/workflows/bob.yml`.** On every push, GitHub runs the layout check and Bob's own
  check on each folder in this list: the same check Bob runs when you give it the plugin. A folder not in the list is never checked.
- **The table in `README.md`.** One line on what your plugin does, so others can find it.
- **The tag (`tiktok-ads/v1`).** A name for this exact version. You give Bob a link to the tag, so what your
  Admin approves is exactly this code; later changes don't reach Bob until you release them.
- **Pushing.** Until the commit and the tag are on GitHub, neither GitHub's check nor Bob can see them.

Then open the repository on GitHub. Next to your commit, a ✓ means Bob would accept the plugin. A ✗ says what to
fix: give that to your agent, fix it, and release it again as `tiktok-ads/v2`. A tag stays on the version it was
given to, so each fix is a new version.

## 4. Give it to Bob

In a Bob chat: *"Add https://github.com/razatg/bobTheOs-plugins/tree/tiktok-ads/v1/tiktok-ads as a plugin."*
Bob's Plugin Builder checks it, runs its test and sends it to your Admin with a short review. Ask your Admin to
tick **Can build plugins** for you if Bob says you can't.

Once your Admin approves it and enters its keys, ask Bob the same questions you asked your own agent. The answers
should match.

## A new version

Change it and test it with your agent as before, then ask your agent to raise its version and say what changed in
its CHANGELOG. Tag it (`tiktok-ads/v2`) and give Bob the new link. Bob keeps the version your Admin approved until
they approve the new one.

## The folder: what goes where, and what it's called

Bob's contract says what Bob **accepts**. This section says what **this repository** accepts: one layout and
one set of names, so every plugin here looks the same and a reviewer knows where to look. You don't need to
read it: your agent follows it when you give it the words in step 2, and `layout_check.py` checks it.

```bash
python3 layout_check.py <folder>
```

It lists every problem at once (Bob's own check stops at the first). `✗` must be fixed before the plugin is
merged or tagged; `⚠` should be fixed, or explained in the pull request. GitHub runs it on every push too.

### The tree

```
<plugin>/                        the plugin's name, e.g. supply-funnel
├── package.yaml                 required: Bob's contract
├── README.md                    required: what it does, for a person
├── CHANGELOG.md                 required: "## <version>" for each release, newest first
├── AGENTS.md                    optional: rules the agent follows in every task with this plugin
├── run.py                       its entry point: python run.py <command> ...
├── pyproject.toml, uv.lock      its libraries, each pinned name==version
├── tools/                       all of its code (Python packages, SQL, registries, configs)
├── apply/                       only if it changes things: the <kind>-apply commands
├── skills/<plugin>-<topic>/     required, at least one
│   ├── SKILL.md                 frontmatter: name (= the folder's name) and description
│   └── references/*.md          pages the skill links to, read only when needed
├── knowledge/*.md               business definitions, glossary, metric rules (package.yaml knowledge:)
└── tests/
    ├── test_<plugin>.py         test_*.py, run with no keys and no network
    └── fixtures/                small made-up files the tests read
```

Nothing else sits at the top. Nothing in it is hidden except `.gitignore` (and no `.agents/`, `.claude/`,
`.codex/`, `.cursor/`, `.vscode/` or `.idea/`: skills go in `skills/`).

### Where your things go

| You have | It goes | Called |
|---|---|---|
| A Python package or scripts (`growthos/`, `src/`, `scripts/`) | `tools/` | `tools/<snake_case>/`, `tools/<snake_case>.py` |
| A CLI entry point (`cli.py`, `__main__.py`, a console script) | `run.py` at the top, calling into `tools/` | `python run.py <command>` |
| Skills in `.agents/skills/`, `.claude/skills/`, `prompts/` | `skills/` | `skills/<plugin>-<topic>/SKILL.md` |
| A skill's long reference pages | next to it | `skills/<plugin>-<topic>/references/<topic>.md` |
| Glossary, knowledge base, metric definitions, requirements | `knowledge/` and `knowledge:` in package.yaml | `knowledge/<topic>.md`, e.g. `knowledge/glossary.md` |
| Rules for every task (an analyst guide) | `AGENTS.md` | `AGENTS.md` |
| Install steps, usage | `README.md` | `README.md` |
| `setup.cfg`, `setup.py`, `requirements.txt` | `pyproject.toml` `[project] dependencies`, pinned, with `uv.lock` | |
| Data exports, workbooks, CSV snapshots (`data/`) | **not in the folder.** Files a client keeps: `inputs:` in package.yaml. Files a person hands over: they arrive in `BOB_INPUT_DIR`. Data it pulls: `BOB_DATA_DIR`, with a `needs: network` command | |
| Outputs, reports it made (`outputs/`) | **not in the folder.** A run writes to `BOB_DATA_DIR` | |
| Test data | `tests/fixtures/`, made up, under 1 MB each | `tests/fixtures/<what>.csv` |
| Keys, tokens, `.env` | **never in the folder.** `secrets:` or `sign_in:` in package.yaml | |

### Names

- **The plugin**: lowercase letters, digits and dashes, 2–40 characters, named for what it covers
  (`supply-funnel`, `google-ads`), not the team or a code name. The folder, `name:` in package.yaml and the
  release tag (`supply-funnel/v1`) all use it.
- **Skills**: `<plugin>-<topic>`, lowercase with dashes (`supply-funnel-assessment`, `supply-funnel-cc-metrics`).
  A plugin with one skill may call it just `<plugin>`. The frontmatter `name` is the folder's name.
- **Commands** in package.yaml: lowercase verbs with dashes (`compare`, `rank-cities`, `investigate-projection`).
  A command that changes something on a platform is `<kind>-apply`, and only that.
- **Code**: Python files and packages in `snake_case`; tests are `tests/test_*.py`.
- **Pages**: lowercase with dashes, `.md` (`knowledge/metric-registry.md`, `references/bike-t1-flow.md`). Only
  `README.md`, `CHANGELOG.md`, `AGENTS.md` and `SKILL.md` are in capitals.
- **Every file and folder**: no spaces, ASCII only, no `final`, `v2`, `copy` or dates in the name (the
  CHANGELOG and tags carry versions).

### Never in the folder

- Real data: client or city numbers, exports, workbooks, outputs, screenshots of dashboards.
- Keys, tokens, passwords, `.env`, key files.
- Paths from someone's machine (`/Users/...`, `/home/...`, `C:\...`): say where a file comes from in words, or
  as an `inputs:` name.
- Build and tool leftovers: `.venv/`, `__pycache__/`, `*.egg-info/`, `build/`, `dist/`, `.DS_Store`.
- Code of Bob's or of another plugin.

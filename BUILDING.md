# Bringing a plugin to Bob

**If it works for you with Claude or Codex, it will work in Bob.** Bob runs your plugin the same way your own
Claude or Codex does: it reads your skill, runs your commands and reads what they print. So build and test it
the way you already work, on your machine, with your agent. When it answers your questions well there, it is
ready for Bob.

## 1. Make it work with your own Claude or Codex

Build it in a folder here (`tiktok-ads/`), the way you normally would: a skill that says when to use it, and
scripts your agent runs. Use it for real questions until the answers are right.

## 2. Make it a Bob plugin

Ask your Claude or Codex, in that folder:

> Make this folder a Bob plugin. Follow Bob's plugin contract (`contract/ver_1.2.md` in
> https://github.com/razatg/bobTheOs) and start from its template (`contract/template`). Keep my code and skill
> as they are. Then run Bob's check on it and fix what it reports.

Your agent adds what Bob needs (`package.yaml`, a test, a README and a CHANGELOG) and checks it. You don't need
to learn the contract.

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

- **The folder list in `.github/workflows/bob.yml`.** On every push, GitHub runs Bob's own check on each folder
  in this list: the same check Bob runs when you give it the plugin. A folder not in the list is never checked.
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

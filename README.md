<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo/dark/logo.svg">
    <img alt="context-kit" src="assets/logo/light/logo.svg" width="420">
  </picture>
</h1>

<p align="center">Project memory and a lean CLAUDE.md for Claude Code.</p>

<p align="center">
  <a href="https://github.com/aahlijia/context-kit/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/aahlijia/context-kit/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/aahlijia/context-kit/releases"><img alt="Latest release" src="https://img.shields.io/github/v/release/aahlijia/context-kit?include_prereleases"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/github/license/aahlijia/context-kit"></a>
  <a href="https://code.claude.com/docs/en/plugins"><img alt="Claude Code plugin" src="https://img.shields.io/badge/Claude%20Code-plugin-bf8700"></a>
</p>

Claude Code is smart on day one and knows nothing about your repo. The
gap closes when somebody writes down what it keeps getting wrong.
context-kit is a Claude Code plugin that does the writing down, and
asks you before it changes anything.

It does three jobs:

- **`/setup`** sorts a repo's instructions so every kind of fact has
  one home, and `CLAUDE.md` stays short.
- **`/save` and `/load`** keep long-term project memory in plain
  markdown under `.memories/`. A SessionStart hook puts a short digest
  of it in context for you, and every subagent gets the gotchas.
- **`/dream`** reads your past sessions in this repo, finds the
  failures and corrections that keep coming back, and proposes fixes.
  You accept or reject each one.

Everything it knows lives in your repo as markdown, in git. No server,
no database, no MCP. The reasoning is in [DESIGN.md](DESIGN.md).

## What it looks like

Every session starts with a digest like this in Claude's context,
before you type anything:

```
[context-kit] Project memory for this repo is in .memories/
Last /save: 2026-12-04 (3 commits since last save).
In flight:
- Checkout moved to the new payments client. Refunds still use the old one.
Next steps:
1. Port refunds, then delete the old client.
2. Add the webhook retry test that keeps getting skipped.
Blockers / open questions:
- Staging webhooks return 401 until the new secret is deployed.
/load adds gotchas, commits since the last save, and decisions by topic.
```

## Install

Add this repo as a plugin marketplace, then install from it:

```sh
claude plugin marketplace add aahlijia/context-kit
claude plugin install context-kit@context-kit --scope user
```

Install it as a plugin, not by copying files into `~/.claude/commands/`.
The skills and the hook call the bundled scripts through
`${CLAUDE_PLUGIN_ROOT}`, which only exists for plugins.

Requires bash and git. `/dream` and `/browse` also need `python3`, 3.9
or newer (the one that ships with macOS is enough). Nothing to
`pip install`.

**Updating later:**

```sh
claude plugin marketplace update context-kit
```

## The loop

```
/setup  ->  work as usual  ->  /save         in the session
               ^                 |
     changes you accepted  <-  /dream        later, from the transcripts
```

| Situation | Run |
|---|---|
| First time in a repo | `/context-kit:setup` |
| Starting a session | nothing (the digest is automatic), or `/load` for the full brief |
| Starting on one specific area | `/load <topic>` |
| Want every memory | `/load --full` |
| Want to read the memories yourself | `/context-kit:browse` |
| Wrapping up a session | `/save` or `/save <note>` |
| Sessions have piled up, or the same mistake keeps happening | `/context-kit:dream` |
| Coming back to proposals you left open | `/context-kit:dream review` |
| Need the full conversation behind a save | `claude --resume <session ID from session_log>` |

The short names (`/setup`, `/dream`, `/save`, `/load`) work too, unless
another plugin already uses one.

## `/setup`: one home per fact

A `CLAUDE.md` that grows for a year ends up holding everything. API
rules, the release checklist, old decisions, a note about what you were
doing last Tuesday. All of it loads into every session, and the longer
it gets, the less of it Claude follows.

`/setup` reads the file and proposes where each section belongs:

| Kind of fact | Home |
|---|---|
| Overview, layout, commands, conventions | `CLAUDE.md`, under 200 lines |
| Guidance for one part of the tree | `.claude/rules/<name>.md` with `paths:` |
| A repeatable procedure | `.claude/skills/<name>/SKILL.md` |
| Something that must happen every time | A hook in `.claude/settings.json` |
| A command that may run unasked, or must never run | A `permissions` rule in `.claude/settings.json` |
| Decisions and traps | `.memories/decisions.md`, `.memories/gotchas.md` |
| In-flight work | `.memories/current_state.md` |
| Facts about your machine that hold in every repo | Your own `~/.claude/CLAUDE.md` |
| Personal preferences | Claude Code's own auto memory |

It shows the whole list first, applies only what you accept, and never
commits. It also adds a short "Where context lives" section to
`CLAUDE.md` so later sessions put new facts in the right place, and
offers a permission rule that makes Claude ask before it edits
`CLAUDE.md` or a rule file. Run it again any time. On a repo that is
already sorted it reports nothing to change.

It counts more than `CLAUDE.md`, because more than `CLAUDE.md` loads
into every session. A file pulled in with an `@path` import loads every
time. So does `CLAUDE.local.md`, and so does any rule without `paths:`.
One of my repos had a 47-line `CLAUDE.md` and 172 lines loading at
startup, most of them in two rules. `/setup` shows that total and sorts
those files too. After one run, 110 of those lines load only when the
work touches the folders they're about.

It prints the size of your own `~/.claude/CLAUDE.md` beside the total.
That file loads in every repo, so text moved there still loads, and
`/setup` won't count it as saved.

Run it in an interactive session. Claude Code asks you before each
write under `.claude/`, and that prompt can't be answered in headless
mode.

## `/save` and `/load`: project memory

`/save` folds what a session learned into `.memories/`, updated in
place. No pile of dated snapshots. `/load` reads it back, checks it
against git, and gives a short brief.

| File | Holds | In git? |
|---|---|---|
| `current_state.md` | In flight, next steps, blockers | No |
| `session_log.md` | Last 10 saves: date, HEAD, session ID, summary | No |
| `decisions.md` | Dated decisions, why, what was rejected | Yes |
| `gotchas.md` | Traps and their fixes | Yes |
| `<topic>.md` | Durable notes on one area | Yes |

`/save` writes a `.memories/.gitignore` that keeps the two volatile
files out of git. Committing them would conflict on every branch merge,
and they're personal anyway. Decisions and gotchas travel with the
repo. Want all of it private? Add `.memories/` to the repo's own
`.gitignore`.

**Worktrees.** A git worktree is a fresh checkout, so the two ignored
files aren't in it, and anything saved there would go when the worktree
is removed. In a linked worktree `/save` and `/load` use the main
checkout's `current_state.md` and `session_log.md`. Every worktree of a
repo shares that one pair, the way Claude Code shares auto memory.
Decisions and gotchas stay on the branch you're on.

The SessionStart hook prints the digest (last save, commits since, in
flight, next steps, blockers) at startup and again after `/clear`. After
a resume or a compaction it prints one line instead, since the
conversation still has the rest. It also speaks up when you're 20
commits past your last save, when git tracks a memory file you haven't
committed, and when a stash holds memory changes. In a repo with no
memory it prints nothing.

Subagents never see that digest, and they're where most failed tool
calls happen. So a SubagentStart hook hands each one the gotcha titles,
as many as fit in about 3,000 characters, plus a count of the rest. In a
repo with no gotchas it prints nothing.

A title only helps if Claude connects it to what's going wrong. So when
`/save` writes a gotcha that comes with an error message, it adds a
line like ``Match: `No space left on device` `` under it. When a tool
call fails with that text, in the main session or a subagent, a
PostToolUseFailure hook puts the whole gotcha right next to the error.
It reads archived gotcha files (`gotchas-archive.md` and friends) too.
Only the last 1,000 characters of the error count, and output
that shows a gotcha file is skipped, so printing a script and then
failing rarely sets it off.
A call that another hook blocks doesn't count as a failure, so those
never trigger it.

## `/browse`: read the memories yourself

`/save` and `/load` are for Claude. `/context-kit:browse` is for you. It
turns everything in `.memories/` into one page and opens it in your
browser: current state on top, then gotchas, decisions, topic notes,
archives, dream reports and the session log. You can search all of it,
narrow it to one file, or keep only what was dated in the last week,
month or 90 days.

A script builds the page from the markdown, so it costs almost no
tokens. The page is read-only. It's a snapshot too, so run the command
again after a save. It lives in `~/.cache/context-kit/browse/`, outside
your repo, at the same address every time. Bookmark it if you like. It
loads nothing from the internet.

## `/dream`: learn from past sessions

Claude Code keeps a transcript of every session, then deletes it after
30 days by default. Those transcripts hold the evidence of what goes
wrong in your repo: the command that fails every time, the thing you
had to say twice. `/dream` reads them before they're gone.

What happens when you run it:

1. A script turns each session into a digest of at most 6 KB: your
   prompts, every failed, denied or rejected tool call with its error
   and what worked next, interrupts, repeated commands, edited files.
   Subagent sessions are included. Credentials are redacted before
   anything is written.
2. Read-only subagents read the digests and report patterns. They are
   handed the digests, not the transcripts.
3. Claude checks each pattern against the repo as it is today, picks
   the right home for the fix, and writes a report to
   `.memories/dream/<date>.md`.
4. You go through the proposals. Accepted ones are applied to your
   working tree. Rejected ones are remembered so they don't come back.

A proposal looks like this:

````markdown
### 1. Use pnpm, not npm [pending]
- **Target:** `CLAUDE.md`, `## Commands`
- **Change:**
  ```
  - Use pnpm, never npm.
  - Test: `pnpm install --frozen-lockfile && pnpm test`
  ```
- **Net lines:** +1 always-loaded
- **Why:** `CLAUDE.md` tells sessions to run `npm test`, which keeps
  failing, and the user has corrected this.
- **Prevalence:** 4 of 6 sessions, counted
- **Evidence:** `1a1b2c3d` 2026-11-21: "stop. this repo uses pnpm, never npm"
````

"Counted" means the script counted it. "Estimated" means a subagent
did. A dream with no proposals is a normal result, and so is a report
that mostly says "below threshold".

**Steering it.** `.memories/dream-steering.md` has two headings.
Rejections land under `## Ignore` on their own. Add lines under
`## Focus on` yourself, or pass a focus for one run:
`/context-kit:dream test failures`.

**Running it unattended.**

```sh
claude -p "/context-kit:dream --report-only" --allowedTools "Edit(/.memories/dream/**)"
```

That writes the report and stops. The one permission it grants is
writing inside the dream folder, so an unattended run can't edit
anything else. Review the report later with `/context-kit:dream review`.

**The reminder.** In a repo that already has memory, the session-start
digest adds one line once ten sessions are newer than the last dream.

### What `/dream` reads and writes

- It reads `~/.claude/projects/<this repo>/`, plus sessions started in
  a subfolder of the repo or in a worktree kept inside it. A separate
  repo cloned inside this one counts as a subfolder. A session filed
  under the same folder name by another path (`app-web` and `app/web`
  share one) is left out.
- Run it from the main checkout. In a linked worktree it reads only
  that worktree's sessions, and its report is deleted with the
  worktree.
- A run reads the 40 most recent unread sessions. Older ones wait for
  the next run.
- Until you accept a proposal it writes only inside `.memories/dream/`,
  which ignores itself in git.
- It never commits. It prints a commit message you can use.
- Redaction is pattern matching (AWS and GitHub tokens, `sk-` keys,
  bearer tokens, JWTs, private key blocks, `NAME=value` secrets,
  passwords in URLs, and password flags such as `--password`,
  `curl -u` and `docker login -p`). It will miss a secret with no
  recognizable shape, so treat `.memories/dream/` as private and read a
  proposal before you accept it.
- A `/dream` turn is left out, from the command to your next prompt, so
  a dream doesn't study its own work. What you do afterwards in the
  same session is read as usual.
- A transcript it can't read is skipped and counted in the index.
- The transcript format belongs to Claude Code and can change. The
  script prints a warning when what it reads stops looking like a
  transcript.

## Cost

| When | Tokens | Tool calls |
|---|---|---|
| Always on | ~110 for the two skill descriptions, plus one line for the dream subagent | 0 |
| Session start, repo with memory | ~300-400 digest | 0 |
| Session start, repo without memory | 0 | 0 |
| Each subagent, repo with gotchas | up to ~350 for the gotcha titles | 0 |
| A failed tool call that matches a gotcha | ~50-200 per matching gotcha, 3 at most | 0 |
| `/load` | ~1.7k (prompt plus injected memory) | 0, plus extra reads for a topic or `--full` |
| `/save` | ~2.3k (prompt plus injected state and git summary) | 0 reads, a few writes through the script |

`/setup`, `/browse` and `/dream` only cost something when you run them,
and their descriptions aren't loaded into context. On Sonnet, proposing moves for
a 282-line `CLAUDE.md` cost about 11 cents, and a dream over six short
sessions about 18 cents. A dream grows with the number of sessions:
each batch of 20 digests is one more subagent.

### Recommended: one home for project state

Claude Code's native auto memory will happily track project state too,
and then you have two copies drifting apart. `/setup` adds the rule to
the repo's `CLAUDE.md`. To apply it everywhere, add this to
`~/.claude/CLAUDE.md`:

```markdown
## Project state lives in .memories/

In a repo with a `.memories/` folder, in-flight work, decisions and
gotchas belong there (maintained by /save). Keep native auto memory to
user preferences, feedback on how to work, and external references.
Overview, layout, commands and conventions belong in the repo's
CLAUDE.md.
```

## What's in here

```
context-kit/
├── .claude-plugin/                   # plugin.json, marketplace.json
├── hooks/hooks.json                  # digest, subagent gotchas, recall on failure
├── scripts/
│   ├── memory-context.sh             # one-pass context for the hook, /load, /save, /setup
│   ├── dream_digest.py               # transcripts -> redacted digests and an index
│   └── memory_page.py                # memories -> one HTML page, for /browse
├── skills/                           # setup, save, load, browse, dream
├── agents/dream-analyst.md           # read-only subagent used by /dream
├── references/
│   ├── homes.md                      # the table of homes, shared by /setup and /dream
│   └── migrate-from-serena.md        # read only when a migration is needed
├── tests/                            # pytest, for the scripts
├── evals/                            # claude plugin eval cases, for the skills
├── assets/logo/                      # logo and marks, light and dark
├── DESIGN.md
├── LICENSE
└── README.md
```

## Coming from the Serena version

Nothing to do by hand:

- The digest and `/load` read `.serena/memories/` when there's no
  `.memories/` yet.
- The first `/save` migrates: state memories are carried over, old
  `session_*` and checkpoint notes are folded in where still relevant,
  and the reference memories (overview, structure, commands) are checked
  against `CLAUDE.md`, with anything missing offered as an edit.
- `.serena/` is never touched. Delete `.serena/memories/` yourself after
  checking the new files.

If you only used Serena for this, remove it afterwards:
`claude mcp remove serena --scope user`.

## Works alongside (optional)

- **Claude Code's own tools.** `/init` writes a first `CLAUDE.md`,
  `/doctor prompt-audit` finds stale or conflicting instructions,
  `/skill-doctor` shows what each skill costs, `/fewer-permission-prompts`
  builds an allowlist, and the `skill-creator` skill builds and tests a
  skill that `/dream` proposes. context-kit points at them instead of
  rebuilding them.
- **ECC's `/save-session` and `/resume-session`**: detailed per-session
  handoffs. `/load` flags a handoff that's newer than the last save, and
  its bootstrap can build memory from old handoffs.
- **dekko** owns symbols and call graphs, so memory never stores them.

## Development

```sh
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
claude plugin validate . --strict
```

The tests run `memory-context.sh` under stock `/bin/bash` in temporary
git repos, and run `dream_digest.py` against transcripts built in code.
Try a change without installing it:
`claude --plugin-dir /path/to/context-kit`.

Bug reports and pull requests are welcome. Start with
[CONTRIBUTING.md](CONTRIBUTING.md).

If context-kit saves you from telling Claude the same thing twice, a
star helps other people find it.

## License

MIT. See [LICENSE](LICENSE).

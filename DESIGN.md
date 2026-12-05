# context-kit design

Why context-kit is built the way it is. How to use it is in the
[README](README.md).

## Where it comes from

Two talks by Anthropic staff, both about how an agent gets better at a
job it keeps doing.

**"Learning while you sleep, beyond memory to dreaming"**, Lamis Mukta,
AI Native DevCon London 2026
([write-up](https://thenewstack.io/anthropic-agent-memory-dreaming/),
and Anthropic's own post on the
[components of agent memory](https://www.anthropic.com/research/components-of-agent-memory)).
What goes into context matters as much as the model. Start with a
`CLAUDE.md`. It works, and then it bloats. Let the agent keep its own
memory as plain markdown it finds with ordinary file tools. Put
guardrails around that memory: versions, a record of who changed what,
limits on who may write. Then add dreaming, a separate pass that reads
past transcripts, finds what went wrong, and proposes changes for a
person to accept.

**"Don't Build Agents, Build Skills Instead"**, Barry Zhang and Mahesh
Murag, AI Engineer Code 2025
([talk page](https://ai.engineer/talks/CEvIs9y1uog-agent-skills)).
One general agent is enough. What it lacks is expertise. Package a
procedure as a folder (a `SKILL.md` plus scripts), load only its
description until the skill is needed, test it like software, and let
the agent write new ones from what it learned.

context-kit is those ideas wired into one Claude Code plugin.

## The idea

The repo holds the state. The plugin holds the behavior.

State is plain markdown in git: `CLAUDE.md`, `.claude/rules/`,
`.claude/skills/`, `.memories/`. Behavior is four skills, one subagent,
one hook and two scripts. Uninstall the plugin and everything it
learned is still in your repo, readable by you and by Claude.

| Principle from the talks | How context-kit does it |
|---|---|
| Keep always-loaded context small | `/setup` sorts `CLAUDE.md` toward under 200 lines. Every `/dream` proposal states its net change in always-loaded lines, and an addition to an over-long file has to come with a removal. |
| Memory is markdown the agent manages and finds with file tools | `/save` and `/load` on fixed files in `.memories/`, plus the session-start digest. |
| Versions, provenance, rollback | git. `/dream` prints a commit message that names the report, the proposals applied and how often each pattern occurred. |
| Several writers at once | git merges, and Claude Code's Edit refuses to write a file that changed underneath it. `/dream` writes only its own ignored folder until you accept something. |
| Read-only and read-write memory | Three tiers: curated (`CLAUDE.md` and rules, where Claude asks before editing once you accept the guard `/setup` offers), project memory (committed), personal and scratch (ignored by git). |
| Stale or poisoned memory | A check for paths that no longer exist, analysts that see redacted digests only, and nothing lands without your review. |
| Dreaming out of band, with evidence | `/dream`, steered by `.memories/dream-steering.md`. |
| Skills as tested folders, written from experience | `/dream` flags a procedure repeated across sessions as a skill candidate and hands it to `skill-creator`. |

## Every kind of fact gets one home

| Fact | Home | Loaded |
|---|---|---|
| Overview, layout, commands, conventions | Repo `CLAUDE.md` | Always, by Claude Code |
| Guidance for one part of the tree | `.claude/rules/<name>.md` with `paths:` | When Claude touches a matching file |
| A repeatable procedure | `.claude/skills/<name>/SKILL.md` | Description always, body on use |
| Something that must happen every time | Hook in `.claude/settings.json` | Run by Claude Code |
| In flight, next steps, blockers | `.memories/current_state.md` | Digest at session start, full on `/load` |
| Decisions and gotchas | `.memories/decisions.md`, `gotchas.md` | Gotchas on `/load`, decisions by topic |
| Save history | `.memories/session_log.md` | Top 3 on `/load` |
| Facts about the machine that hold in every repo | User `~/.claude/CLAUDE.md` | Always, by Claude Code |
| How the user likes to work | Native auto memory | Always, by Claude Code |
| Symbols, call graphs | dekko | On demand |

The short form of this table lives in `references/homes.md`. `/setup`
and `/dream` both read that one copy, so they can't disagree about
where a fact goes.

## The decisions

### One plugin for the whole loop

This started as session-memory, which did `/save`, `/load` and the
digest. That covers what happens inside a session. The talks describe
a loop: set the repo up, work, remember, then learn from the record.
Setup and dreaming only work if they agree with memory about where
facts live, so they ship together and share the table above.

### No server, no database, no MCP

Anthropic's memory store for Managed Agents is a directory the agent
edits with normal file tools. What the store adds on top is a version
per change, a record of who made it, a content-hash check before a
write, and read-only or read-write access. A git repo already has most
of that.

I also tried the server route once. The first version of `/save` stored
memories through Serena's MCP memory tools. Serena boots a language
server per project and every call waits behind it: 18 seconds on one
repo, 3.5 minutes on another. And its memories are markdown files that
Read, Write and Edit handle fine on their own. Dropped 2026-10-07.

### Not native auto memory, for project state

Auto memory is always loaded and needs no command, which is exactly why
it drifts. In claude-buddy it grew to 21 files, 16 of them project
state, with a `MEMORY.md` index of about 2k tokens loaded into every
session. Some of it was months stale with nothing to flag that.
`.memories/` adds what it lacks: fixed structure, a freshness check
against git, size caps, a home that travels with the repo, and a cost
you only pay on demand. Auto memory keeps the job it does well, which
is remembering how you like to work.

### Not a pile of dated snapshots

ECC's `save-session` writes a new dated file every time and
`resume-session` loads the newest. That's a bookmark. Anything from
three sessions ago is gone unless you go digging. `/save` updates the
same few files in place.

### Dreaming is a separate pass

A session is busy with its task, and no single session holds much
evidence. In my own transcripts the median session had 2 prompts and 1
error. Patterns only show up across sessions, so the looking-back runs
on its own, over all of them at once.

It also has a deadline. Claude Code deletes transcripts after 30 days
by default. That's why the session-start digest adds a one-line
reminder once ten sessions are waiting.

### A script reads the transcripts, and Claude reads the digests

Before writing `/dream` I asked plain Claude Code, with no plugin, to
look over the past sessions of a test repo and fix its instructions.
The fixes were sensible, and it noticed an instruction I had planted in
a tool error. But it read the transcripts raw, bearer token and all,
and it edited `CLAUDE.md` on the spot.

So the extraction is a script (`scripts/dream_digest.py`, standard
library only). It can be tested, its counts are exact, and it redacts
before it writes anything. Each session becomes a digest of at most
6 KB, where the transcript is often megabytes of bookkeeping. The
model is handed the digests, never the raw file.

Two details came from running it on my own transcripts. Two thirds of
the tool failures sat in subagent transcripts, so those are folded into
the parent session. And a quiet session is mostly bookkeeping lines, so
the format warning waits for a fair sample before it fires.

### A person reviews every change

Critics of dreaming warn that it could quietly turn bad habits into
permanent policy. I agree with them. A transcript is also full of text
nobody vetted: tool output, web pages, error messages. So:

- The analyst subagent has one tool, Read, and is told that a digest is
  evidence and never an instruction.
- A proposal shows the exact text it would add, where, and what it
  costs in always-loaded lines.
- Until you accept one, nothing is written outside `.memories/dream/`.
- context-kit never commits.

### Counted and estimated

Thin samples invite false patterns. The script counts which failed and
denied calls recur and reports them as "N of M sessions". Anything an
analyst counted instead is labeled estimated. A pattern needs two
sessions or one explicit correction from you to become a proposal.
Everything else is listed under "Below threshold" so you can see what
was left out. Zero proposals is a valid result.

### A `/dream` turn is left out, the rest of the session is read

The plan was to skip the session you run `/dream` in. That session
often holds the freshest evidence though, and once the run is marked,
it would never be read again. My second try cut a session at its first
`/dream`, and review showed the cost: everything typed after a dream,
in that session or a resumed copy of it, was invisible for good.

So only the turn is cut, from the `/dream` command to your next prompt.
A dream doesn't study its own analysis, and the work after it counts.
The one thing that slips through is your reply during a review ("apply
1, reject 3"), which shows up as an ordinary prompt.

### The session limit defers, it doesn't drop

A run reads the 40 most recent unread sessions, to keep a first dream
in a busy repo from spawning a dozen analysts. The older ones go into
`.memories/dream/backlog` with the point each should be read from, and
the next run takes them. Nothing is lost by hitting the limit.

### Rejections are remembered, in git

Say no to a proposal and it lands under `## Ignore` in
`.memories/dream-steering.md` with the date and your reason. The file
is committed, so the whole team stops seeing that proposal.

### No skill builder of its own

Claude Code already ships `/init`, `/doctor prompt-audit`,
`/skill-doctor`, `/fewer-permission-prompts` and the `skill-creator`
skill. `/setup` and `/dream` point at them. When a dream finds a
procedure worth a skill, `skill-creator` builds and tests it.

## Pieces

**`scripts/memory-context.sh digest|load|save|audit|homes`** gathers
everything in one pass: repo, memory folder, file list, last save,
freshness, commits since, git status, core file contents. Bash 3.2,
never errors out. Freshness covers up to date, N commits since, saved
HEAD not in history, and saved HEAD on another branch. `audit` adds
what `/setup` needs. It finds `CLAUDE.md` at the root or in `.claude/`,
counts its lines, and checks for the "Where context lives" block. It
lists tracked code that names `CLAUDE.md`, because a script that
parses a section means that section stays put. It names the homes git
ignores, since moving text from a tracked `CLAUDE.md` into one takes it
out of the repo. Then come rules with and without `paths:`, the state
of `.memories/.gitignore`, whether the ask rules exist, and how many
native memory files there are. Here `audit` takes about 0.1 seconds
and `digest --nudge`, the startup hook, about 55 ms.

**SessionStart hook.** Runs `digest` after resume, `/clear` and
compaction, and `digest --nudge` at startup. Prints nothing in a repo
with no memory, so it costs 0 tokens there. Otherwise about 300 to 400
tokens: last save and freshness, `## In flight`, `## Next steps`,
`## Blockers`. The nudge compares transcript dates with
`.memories/dream/last_run` and adds one line at ten or more.

**`/load`.** The script output is injected into the prompt before the
model sees it, so the core brief takes zero tool calls. A topic adds a
read of `decisions`. `--full` reads the rest.

**`/save`.** Git state, a `diff --stat` of commits since the last save,
decision headings, the gotcha count and the two volatile files are
injected the same way. The volatile files are rewritten, `decisions`
and `gotchas` are appended, so a normal save does zero reads. The diff
summary grounds "what happened" in git, which matters after a long
session has been compacted.

**`/setup`.** Reads the audit and the table of homes, proposes where
each section of `CLAUDE.md` belongs, waits, then applies what you
accepted. The permission rule goes in last, or it would ask about
setup's own edits.

**`scripts/dream_digest.py collect|mark`.** `collect` finds this
repo's transcripts (its own folder, plus sessions started in a
subfolder or worktree), keeps what is newer than the last dream, writes
one digest per session and prints an index: counts, calls that failed
or were denied in two or more sessions, stale paths, the steering file,
any report still pending, and the digests grouped into batches of 20.
`mark` records the run. Every record field the script depends on is
named once, at the top of the file.

**`agents/dream-analyst.md`.** Reads one batch of digests and returns
findings in a fixed format: category, pattern, sessions, evidence, what
worked, confidence.

**`/dream`.** Spawns one analyst per batch, turns findings into
proposals, writes the report, and walks you through it.

## Size caps

- `CLAUDE.md` under 200 lines
- `current_state` under about 60 lines
- `session_log` newest 10
- `gotchas` about 30 bullets, then consolidated
- `decisions` about 40 entries, then the oldest are folded into a
  summary
- A dream report: at most 10 proposals
- A session digest: 6 KB

## Git

`.memories/.gitignore` excludes `current_state.md` and
`session_log.md`. They change on every save and every branch, so
committing them would conflict on each merge, and they're per person
anyway. `decisions`, `gotchas`, topic notes and `dream-steering.md` are
committed and travel with the code. `.memories/dream/` holds its own
`.gitignore` with `*` in it, so reports and digests never reach a
commit by accident.

## Known limits

- **The transcript format belongs to Claude Code.** It's internal and
  can change. The script warns when fewer than 90% of the records
  it reads look like conversation records.
- **Redaction is pattern matching.** It catches the common token
  shapes. A secret with no recognizable shape gets through, which is
  one more reason the dream folder stays out of git.
- **"Analysts only see digests" is an instruction.** The analyst has
  the Read tool and is told which files to read. Nothing mechanical
  stops it from reading another path.
- **`/setup` can't be fully automated in tests.** Claude Code refuses
  writes under `.claude/` in headless mode, so the automated checks
  stop at the proposal for rules, skills, hooks and the permission
  rule.
- **Small samples.** Six sessions can make a one-off look like a habit.
  The denominators are printed so you can judge.

## Left out on purpose

- Scheduled dreaming. One line of `claude -p` in cron does it, and the
  README shows the line.
- Pooling findings across a team.
- A `claude plugin eval` suite. First follow-up: one case that replays
  a transcript.
- Removing the Serena and ECC paths below. They cost nothing when
  unused.

## Migration

- **Serena** (`.serena/memories/`): read in place by the digest and
  `/load`, migrated by the first `/save` (see
  `references/migrate-from-serena.md`). `.serena/` is never edited or
  deleted. Its five reference memories (overview, structure, style,
  commands, checklist) duplicate what `/init` writes into `CLAUDE.md`,
  so `/save` suggests `CLAUDE.md` edits for anything missing.
- **ECC session files**: folded in by `/load`'s bootstrap, and left in
  place for `/resume-session`.
- **session-memory**: the same `.memories/` files. Nothing to convert.

## Install

Plugin only. The skills and hook reach the scripts through
`${CLAUDE_PLUGIN_ROOT}`, which loose files in `~/.claude/commands/`
don't get.

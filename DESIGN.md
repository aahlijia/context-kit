# context-kit design

Why context-kit is built the way it is. How to use it is in the
[README](README.md).

## Where it comes from

Three talks by Anthropic staff. Two are about how an agent gets better
at a job it keeps doing. The third is Claude Code's creator on how to
use it day to day.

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

**"Mastering Claude Code in 30 minutes"**, Boris Cherny, Code with
Claude 2025
([video](https://www.youtube.com/watch?v=6eBSHbLKuN0)).
Most of what it says about context was already here: keep
`CLAUDE.md` short, decide who each piece of context is for, share what
the team needs. Three things weren't. Instructions load from more
places than `CLAUDE.md`. A permission rule checked into the repo is
enforced, where a sentence only asks. And people who lean on Claude
Code run several sessions at once, in git worktrees.

context-kit is those ideas wired into one Claude Code plugin.

## The idea

The repo holds the state. The plugin holds the behavior.

State is plain markdown in git: `CLAUDE.md`, `.claude/rules/`,
`.claude/skills/`, `.memories/`. Behavior is five skills, one subagent,
three hooks and three scripts. Uninstall the plugin and everything it
learned is still in your repo, readable by you and by Claude.

| Principle from the talks | How context-kit does it |
|---|---|
| Keep always-loaded context small | `/setup` counts everything that loads into every session (`CLAUDE.md`, the files it imports, `CLAUDE.local.md`, rules without `paths:`) and sorts it toward under 200 lines. Every `/dream` proposal states its net change in always-loaded lines, and an addition to an over-long file has to come with a removal. |
| Memory is markdown the agent manages and finds with file tools | `/save` and `/load` on fixed files in `.memories/`, plus the session-start digest. |
| Versions, provenance, rollback | git. `/dream` prints a commit message that names the report, the proposals applied and how often each pattern occurred. |
| Several writers at once | git merges decisions and gotchas. Nothing locks `current_state`: if two saves overlap, the later one wins. `/dream` writes only its own ignored folder until you accept something. |
| Read-only and read-write memory | Three tiers: curated (`CLAUDE.md` and rules, where Claude asks before editing once you accept the guard `/setup` offers), project memory (committed), personal and scratch (ignored by git). |
| Stale or poisoned memory | A check for paths that no longer exist, analysts that see redacted digests only, and nothing lands without your review. |
| Dreaming out of band, with evidence | `/dream`, steered by `.memories/dream-steering.md`. |
| Skills as tested folders, written from experience | `/dream` flags a procedure repeated across sessions as a skill candidate and hands it to `skill-creator`. |
| Enforce with a rule where a sentence isn't enough | A call that keeps getting denied or refused routes to a `permissions` rule in `.claude/settings.json`. An `allow` proposal names one command and says it widens what Claude may do. |
| Several sessions at once, in worktrees | Every worktree of a repo shares the main checkout's `current_state` and `session_log`. |

## Every kind of fact gets one home

| Fact | Home | Loaded |
|---|---|---|
| Overview, layout, commands, conventions | Repo `CLAUDE.md` | Always, by Claude Code |
| Guidance for one part of the tree | `.claude/rules/<name>.md` with `paths:` | When Claude touches a matching file |
| A repeatable procedure | `.claude/skills/<name>/SKILL.md` | Description always, body on use |
| Something that must happen every time | Hook in `.claude/settings.json` | Run by Claude Code |
| A command that may run unasked, or must never run | `permissions` in `.claude/settings.json` | Enforced by Claude Code |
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

This started as a plugin that only did `/save`, `/load` and the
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

### The HTML page is a view, never a copy

Memory stays markdown because Claude reads it, edits it and diffs it.
That's a poor way for a person to go through 80 decisions. So `/browse`
builds an HTML page from the files, and nothing ever reads the page
back.

I thought about having a skill write HTML docs and a script patch them
on each `/save`. That gives every fact a second home, and the two would
drift. Rebuilding the whole page takes a fraction of a second, so
there's nothing to patch. It happens when you ask for the page, because
`/dream` and your own edits change these files too. Memories quote
outside text, so all of it is escaped and the page's own policy blocks
any script but its own.

### Every worktree shares one current state

`current_state.md` and `session_log.md` are ignored by git, and a git
worktree is a fresh checkout. I ran the digest from a new worktree of
this repo. It said "Last /save: never" and showed no in-flight work, in
a repo saved that same day. A `/save` there would have written a copy
that goes when the worktree is removed.

So in a linked worktree those two files are the main checkout's, for
reading and for writing. Claude Code does the same with auto memory.
Decisions and gotchas are tracked, so they stay on the branch and merge
like code.

I passed on `.worktreeinclude`. It copies ignored files into a worktree
when Claude Code creates one, so the brief would be right at the start.
A save would still be lost with the worktree, and one made with plain
`git worktree add` gets nothing. I also passed on a state per worktree.
Sessions running side by side are when you most want one list of what's
in flight.

The cost is that a save on one branch rewrites a file the other
branches read. So `/save` keeps the items it finds for other branches
and names the branch on its own.

### The 200 lines count everything that always loads

`/setup` used to count `CLAUDE.md` and stop. In dekko that file is 47
lines, and 172 load into every session, because two rules have no
`paths:`. A `CLAUDE.md` that is one `@AGENTS.md` line counted as 1.

The audit now lists every file that loads at startup: `CLAUDE.md`,
`CLAUDE.local.md`, what they import, and rules without `paths:`. It
follows imports four hops and skips code spans and fences, as Claude
Code does. The 200-line target applies to the total.

Your own `~/.claude/CLAUDE.md` loads too and isn't in the total. It
belongs to every repo on the machine, so one repo's `/setup` shouldn't
sort it. The audit prints its size on a line of its own, and the first
run on dekko is why. `/setup` gave one rule `paths:` and moved 15 lines
of shell notes into my own file. The report said 172 lines had become
47. Only 110 of those were cut. The other 15 still load in every dekko
session, and now in every other repo too. So a proposal that moves text
into that file shows its size before and after, and leaves those lines
out of the saving.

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
sessions to become a proposal, or one correction from you that reaches
past the task you typed it in. Everything else is listed under "Below
threshold" so you can see what was left out. Zero proposals is a valid
result.

That last part about reach came later. Boris Cherny and Katelyn Lesse
talked on the Lex Fridman Podcast about how long it took to get memory
right in Claude Code. You ask for one button to be red, and the model
remembers that buttons are always red. `/dream` had the same problem. I
asked for one test run with two workers at most, and it proposed a
permanent cap. Now a correction counts on its own when your words say
it's a standing rule, or when it repeats one you already wrote down.
Said about the task in hand, it waits for a second session.

### Remove the cause before adding a guard

When an applied fix keeps failing, `/dream` first looks for a setting
that makes the failure impossible, and takes the old fix out in the same
proposal. The zsh glob trap taught me this. I had a rule, then a hook
that blocked the command, then a hook that rewrote it, and the rewriting
caused new refusals. In the end one shell option replaced the hook.
The same podcast has the short version: the simple thing tends to win,
and scaffolding gets deleted as models get better.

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

### A denial can become a permission rule

The dream index counted calls denied in two or more sessions from the
start, and the table of homes had nowhere to send them. A denial could
only turn into a sentence in `CLAUDE.md`, and a sentence is a request.

Now it routes to `permissions` in `.claude/settings.json`: `deny` or
`ask` when stopping the call was right, `allow` when it wasn't. `allow`
is the risky direction. It widens what Claude does without asking, on
evidence that came out of a transcript. So an `allow` proposal names
the one command that was blocked, never a wider pattern, and its Why
says what it widens. For read-only calls you keep approving by hand,
`/fewer-permission-prompts` is the tool, and `/setup` points at it.

### No skill builder of its own

Claude Code already ships `/init`, `/doctor prompt-audit`,
`/skill-doctor`, `/fewer-permission-prompts` and the `skill-creator`
skill. `/setup` and `/dream` point at them. When a dream finds a
procedure worth a skill, `skill-creator` builds and tests it.

## Pieces

**`scripts/memory-context.sh digest|load|save|log|audit|homes|browse`** gathers
everything in one pass: repo, memory folder, file list, last save,
freshness, commits since, git status, core file contents. Bash 3.2,
never errors out. Freshness covers up to date, N commits since, saved
HEAD not in history, and saved HEAD on another branch. In a linked
worktree it reads `current_state` and `session_log` from the main
checkout and prints that folder as `STATE`. `audit` adds what `/setup`
needs. It finds `CLAUDE.md` at the root or in `.claude/`, counts its
lines, totals everything else that loads into every session, prints
the size of your own `~/.claude/CLAUDE.md`, and checks for the "Where
context lives" block. It
lists tracked code that names `CLAUDE.md`, because a script that
parses a section means that section stays put. It names the homes git
ignores, since moving text from a tracked `CLAUDE.md` into one takes it
out of the repo. Then come rules with and without `paths:`, the state
of `.memories/.gitignore`, whether the ask rules exist, and how many
native memory files there are. Here `audit` takes 0.11 to 0.14 seconds
and `digest --nudge`, the startup hook, about 55 ms.

**SessionStart hook.** Runs `digest --nudge` at startup, `digest` after
`/clear`, and `digest --short` after resume and compaction. Prints
nothing in a repo with no memory, so it costs 0 tokens there. Otherwise
about 350 to 800 tokens: last save and freshness, `## In flight`,
`## Next steps`, `## Blockers`. Each line stops at 200 characters,
because it loads in every session. `/load` shows the whole line.

**SubagentStart hook.** Runs `subagent`. A subagent starts without the
digest, and when I went through real sessions, most failed tool calls
were in subagents, repeating gotchas the repo had already written down.
Now each subagent gets the gotcha titles as JSON `additionalContext`
(this event ignores plain stdout), cut at 3,000 bytes with "N more in
.memories/gotchas.md" after. It was 1,300 until 0.1.13, and that dropped
19 of the 36 titles in my biggest repo. 3,000 fits most files at the fold
limit of 30. Titles only, about 750 tokens at most.
The subagent can read the file when a title matches what it's doing.

**PostToolUseFailure hook.** Runs `recall` with the failure event on
stdin. A title in context still got missed: in the main thread, most
repeats happened with the gotcha right there in the digest. So the
trap has to show up at the moment it fires. A gotcha can carry a
``Match: `text` `` line (several texts joined with `or`), and `recall`
answers with each gotcha, archived ones included, whose text is in the
event's `error`. Up to 3, each cut at 800 bytes. Plain substring match,
case-sensitive, no regex: the text is copied from a real error, and a
regex written from memory would miss more than it caught. It searches
the error only, not the command, so a gotcha doesn't fire just because
a command mentions it.

It searches only the last 1,000 bytes of that error, and it skips output
that shows a gotcha. The first 4 hits in my own repos were all false
alarms: a command printed a script or the gotchas file, then failed on
something else, and the text was in what it printed. The numpy, Pillow,
C# and glob errors I checked all sat within 700 characters of the end.
This does miss an error with a lot of output after it. I'll take that
trade, because the wrong gotcha next to an error sends Claude the wrong
way. Bash has no JSON parser, so the script cuts the
error out of the raw event and escapes each Match text the same way
before comparing. This hook never sees a call that a PreToolUse hook
denied; those only show up in the transcript.

Each time `recall` shows a gotcha, it writes the date and the title to
`.git/context-kit/recall_hits`. That's git's own folder, so nothing gets
committed and every worktree shares one log. It's the evidence a fold
never had. Before, `/save` dropped "the ones this repo no longer hits"
on a guess, and 7 of the 15 repeats I traced came from traps it had
archived. Now the `FOLD:` line comes with two lists. STILL BITING names
every trap recall showed on a failed tool call in the last 30 days, and
those stay. QUIET names every trap with a Match line that nothing
matched in 30 days, and that's where cutting starts. A folded trap
with a Match line goes to `gotchas-archive.md`, where recall still finds
it, and the fold names any archived trap that fires again so it can
come back. Each new gotcha
gets an `Added:` date, so a trap from last week doesn't look quiet. A
quiet trap might still be doing its job, so the list says where to
start and nothing more.

`/dream` does the same for the rules it applied. A fix that came back
shows up as RECURRED AFTER FIX. A fix nothing has tripped in 5 or more
sessions since shows up as QUIET SINCE APPLIED, and the report lists it
under "Quiet rules" with its original Why. I took that from Anthropic's
prompting talk at Code with Claude. A patch written for an older model
can outlive its problem and start causing new ones, so keep the reason
next to the rule and check it now and then. The report only proposes
removing a rule when its reason is gone from the repo.

Both of those lists need `Match` text to count, and most of my applied
rules had none: 20 of 28 across four repos. So `collect` also lists
those under APPLIED, NOT TRACKED, and `/dream` checks each one's Why
against the repo. A rule it checked stays off the list for 30 days.

The short form is one line of freshness. The conversation still holds
the rest after a compaction, and the full digest used to go in again
every time: 87 times over 10 sessions in one game repo, about 64k
tokens, mostly the same stale state. Both forms add a line at 20
commits since the last save, and one when a memory file git tracks has
uncommitted changes or a stash holds memory. `/save` never commits, so
nothing else would tell you, and in that same repo one stash hid 16
days of gotchas and decisions. The nudge compares transcript dates with
`.memories/dream/last_run` and adds one line at ten or more.

**`/load`.** The script output is injected into the prompt before the
model sees it, so the core brief takes zero tool calls. A topic adds a
read of `decisions`. `--full` reads the rest.

**`/save`.** Git state, a `diff --stat` of commits since the last save,
decision headings, the gotcha count and `current_state` are injected
the same way. `current_state` is rewritten, `decisions` and `gotchas`
are appended, so a normal save does zero reads. Those writes go
through the script too, as heredocs fed into it. A plain `cat > file`
stops for approval outside auto mode even with the skill's allowed-tools,
and a call into the script doesn't. The model never sees
`session_log`: `log` puts the new entry on top and keeps ten. Copying
the log back out by hand cost up to 1,600 output tokens a save. Past 40
decisions the script prints a `FOLD:` line, since the rule alone in the
skill didn't get followed (oodleflow reached 88). The diff
summary grounds "what happened" in git, which matters after a long
session has been compacted.

**`/setup`.** Reads the audit and the table of homes, proposes where
each section of `CLAUDE.md` belongs, waits, then applies what you
accepted. The permission rule goes in last, or it would ask about
setup's own edits.

**`/browse` and `scripts/memory_page.py`.** `memory-context.sh browse`
finds the memory folders the way `/load` does, hands them to the Python
script and opens the result. The script splits each file into entries (a
`###` heading, a top-level bullet or a paragraph) and renders the bits
of markdown memories use. Anything it doesn't know is shown as typed.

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

**`evals/`.** The scripts have pytest. The skills are prose, and prose
can break too, so each case here builds a small repo, runs one skill in
it with `claude plugin eval` and grades what Claude did. A change to a
skill's wording starts with a case the old wording fails. If the old
wording passes, I usually drop the change. I run these by hand because
every run costs money, so CI doesn't.

## Size caps

- Always-loaded instructions under 200 lines in total, `CLAUDE.md`
  included
- `current_state` under about 60 lines
- `session_log` newest 10
- `gotchas` about 30 bullets, then consolidated
- `decisions` 40 entries, then the oldest are folded into a summary
- The session-start digest: 200 characters a line
- A dream report: at most 10 proposals
- A session digest: 6 KB

## Git

`.memories/.gitignore` excludes `current_state.md` and
`session_log.md`. They change on every save and every branch, so
committing them would conflict on each merge, and they're per person
anyway. A linked worktree has no copy of them, so it uses the main
checkout's. `decisions`, `gotchas`, topic notes and `dream-steering.md` are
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
- **`/dream` belongs in the main checkout.** Run from a linked
  worktree, it reads only that worktree's sessions, and its report is
  deleted with the worktree.
- **The always-loaded count stops at the repo.** Your own
  `~/.claude/CLAUDE.md`, your user rules and any managed policy file
  load too and aren't in the total. The audit prints the size of the
  first and doesn't look at the other two.

## Left out on purpose

- Scheduled dreaming. One line of `claude -p` in cron does it, and the
  README shows the line.
- Pooling findings across a team.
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

## Install

Plugin only. The skills and hook reach the scripts through
`${CLAUDE_PLUGIN_ROOT}`, which loose files in `~/.claude/commands/`
don't get.

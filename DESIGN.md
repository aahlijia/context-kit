# context-kit design: `/save` and `/load`

Design for bringing back what SuperClaude's `/sc:save` and `/sc:load`
did well: project knowledge that builds up over months, not a pile of
one-off session snapshots. Drafted 2026-10-06, reworked 2026-10-07.

## The short version

Every kind of fact gets exactly one home:

| Fact | Home | Loaded |
|---|---|---|
| Overview, layout, commands, conventions, definition of done | Repo `CLAUDE.md` | Always, by Claude Code |
| In flight, next steps, blockers | `.memories/current_state.md` | Digest at session start, full on `/load` |
| Decisions and gotchas | `.memories/decisions.md`, `gotchas.md` | Gotchas on `/load`, decisions by topic |
| Save history | `.memories/session_log.md` | Top 3 on `/load` |
| How the user likes to work | Native auto memory | Always, by Claude Code |
| Detailed mid-task handoff | ECC `/save-session` files | `/resume-session` |
| Symbols, call graphs | dekko | On demand |

## Why not just keep using ECC's commands?

ECC's `save-session` writes a new dated file every time, and
`resume-session` loads the newest one. That's a bookmark. Anything from
three sessions ago is effectively gone unless you go digging.

## Why not Serena? (dropped 2026-10-07)

The first version stored memories through Serena's MCP memory tools:

- **Cold start.** Serena boots a language server for the project, and
  every tool call waits behind it in one queue. With the symbol tools
  off, nothing used that server, but the first memory call still waited
  for it: ~0.25s on a Python repo, 18s on recall, 3.5 minutes on zed,
  never finishing on claude-buddy.
- **No real value added.** Serena memories are plain Markdown files, and
  its memory tools do what Read / Write / Edit already do.

## Why not native auto memory?

It's always loaded and needs no command, which is exactly why it drifts.
In claude-buddy it grew to 21 files, 16 of them project state, with a
`MEMORY.md` index of ~2k tokens loaded into every session (~3k in dekko),
some of it months stale with nothing to flag that. `.memories/` adds what
it lacks: fixed structure, a git freshness check, size caps, a repo-local
home that can travel, and on-demand cost. The two are kept from
overlapping by a CLAUDE.md rule (in the README) plus a one-line reminder
in the digest.

## Why the five Serena "stable" memories were cut

`project_overview`, `codebase_structure`, `code_style_conventions`,
`suggested_commands` and `task_completion_checklist` are what `/init`
writes into `CLAUDE.md`, which Claude Code already loads every session.
Keeping them in memory too meant ~3k tokens of duplication per project
and two places to update. `/save` now suggests `CLAUDE.md` edits instead.

## Pieces

**`scripts/memory-context.sh digest|load|save`**: gathers everything in
one pass (repo, memory folder, file list, last save, freshness, commits
since, git status, newer ECC handoff, core file contents). Bash 3.2,
~50ms, never errors out. Freshness covers: up to date, N commits since,
saved HEAD not in history, saved HEAD not an ancestor (other branch).

**SessionStart hook** (`startup|resume|clear|compact`): runs `digest`.
Prints nothing in a repo with no memory, so it costs 0 tokens there.
Otherwise ~300-400 tokens: last save and freshness, `## In flight`,
`## Next steps` and `## Blockers`. That's the whole core brief, so
`/load` is for gotchas, commits since, topics and `--full` rather than
a routine every session. The one-home rule is in `CLAUDE.md` only; the
digest used to repeat it, which was ~40 tokens per session for a rule
Claude Code already loads.

**`/load`**: the script output is injected into the prompt with
`` !`…` `` before the model sees it, so the core brief takes zero tool
calls. The script also emits a `PURPOSE` line (first prose line of
`CLAUDE.md` or the README), so the brief's header never triggers a
README read. A topic adds a `decisions` read; `--full` reads the rest.
No memory → bootstrap from ECC handoffs if there are any, else say
`/save` will start it, and suggest `/init` if there's no `CLAUDE.md`.

**`/save`**: the script output (git state, a `diff --stat` of commits
since the last save, decision headings, gotcha count, and the full
`current_state` and `session_log`) is injected the same way. All four
files are written with Bash heredocs: the two volatile ones are
rewritten from the injected copies, `decisions` and `gotchas` are
appended, so a normal save does zero reads. The diff summary matters
most for smaller models and long sessions: it grounds "what happened"
in git rather than in a context that may have been compacted. The session ID comes from `${CLAUDE_SESSION_ID}`.
Migration instructions live in `references/` and are only read when the
script reports `STATUS: migrate`.

## Size caps

- `current_state` under ~60 lines
- `session_log` newest 10
- `gotchas` ~30 bullets, then consolidated
- `decisions` ~40 entries, then the oldest are folded into a summary

## Git

`.memories/.gitignore` (written on the first save) excludes
`current_state.md` and `session_log.md`. They change on every save and
every branch, so committing them would conflict on each merge, and
they're per-person anyway. `decisions`, `gotchas` and topic notes are
committed and travel with the code. In a worktree, `.memories/` is per
worktree, which matches how in-flight state actually works.

## Migration

- **Serena** (`.serena/memories/`): read in place by the digest and
  `/load`, migrated by the first `/save` (see
  `references/migrate-from-serena.md`). `.serena/` is never edited or
  deleted.
- **ECC session files**: folded in by `/load`'s bootstrap, and left in
  place for `/resume-session`.

On the original machine, Serena memories existed in claude-buddy,
claude-gemini-agents and zed. ECC files existed for claude-buddy,
claude-gemini-agents, dekko, oodleflow, personal-resources, recall,
site-scraper, unstuck and writteninpixels.studio.

## Install

Plugin only. The skills and hook reach the script through
`${CLAUDE_PLUGIN_ROOT}`, which loose files in `~/.claude/commands/`
don't get.

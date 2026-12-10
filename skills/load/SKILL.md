---
name: load
description: Load this project's long-term context from .memories/ (current state, gotchas, decisions), check it against git for staleness, and brief before starting work.
argument-hint: "[topic | --full]"
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/scripts/memory-context.sh" *)
---

# Load

Restore long-term project context at the start of a session. Counterpart
to `/save`. For picking up a specific half-finished task in detail, run
`/resume-session` after this.

Argument: $ARGUMENTS

- empty: core context only
- `<topic>`: core context plus everything relevant to the topic
- `--full`: every memory

## Context (already gathered)

```!
"${CLAUDE_PLUGIN_ROOT}/scripts/memory-context.sh" load
```

Everything above came from one script run: repo, purpose, memory
folder, file list, last save and freshness, commits since, a newer ECC
handoff if there is one, the contents of `current_state`, the gotcha
titles with their line numbers, and the top of `session_log`. WATCH
OUT FOR names every gotcha title: the trap that bites is often one that
looks unrelated to the next steps. Read in full, by line range
(`sed -n`), only the gotchas whose titles touch the next steps, never
the whole file. Don't re-read any of it, and don't open
`CLAUDE.md` or the README for the brief: `PURPOSE` is already there.

## Process

1. **`MEMORY: none`** → go to **Bootstrap** and stop after it.
   **A `STATE:` line** → this is a linked git worktree, and
   `current_state` and `session_log` are the main checkout's, shared by
   every worktree. Say so in one line of the brief: an item there may
   belong to another branch. **A `MEMORY:` line naming the main
   checkout** → the same, and the decisions and gotchas are the main
   checkout's too: none is checked out in this worktree.
2. **Legacy Serena folder** → read from it as-is. Don't write anything.
   Note in the brief that the next `/save` migrates it to `.memories/`.
   If `current_state` is missing there, also Read `project_overview.md`
   so the brief has something to stand on.
3. **Topic given:** Read `decisions.md` and keep only entries matching
   the topic. Read any other listed file whose name matches it.
4. **`--full`:** Read every listed file not already shown above.
5. Brief, then ask what to work on. Don't start working on your own.

## Brief

Keep it tight. The session-start digest has already shown the
in-flight, next-steps and blockers sections, so don't repeat
`current_state` line by line: condense it, and spend the words on what
the digest didn't have (freshness, commits since, gotchas, topic).

```
PROJECT: <repo name>, <PURPOSE line>
LAST SAVE: <date> (<freshness>)

WHERE THINGS STAND:
<in flight + blockers, condensed to a few lines>

NEXT STEPS:
<from current_state, one line each>

WATCH OUT FOR:
<the gotchas that touch the next steps, one line each with what to do;
 then "Also recorded:" and every other gotcha title, separated by "; ";
 any UNCOMMITTED MEMORY or STASHED MEMORY line, word for word;
 "nothing recorded" when there are no gotchas>

<topic findings, if a topic was given>
<commits since last save (flag current_state as possibly stale) /
 newer /resume-session handoff / pending Serena migration, if any>
```

## Bootstrap (no memories yet)

Say this project has no memory yet. Then:

- **ECC session files exist** (`~/.claude/session-data/<project>/`,
  where `<project>` is the repo folder name): offer to build memory from
  them. If the user agrees, Read the newest 5 in full and skim older ones,
  then create `.memories/` the way `/save` does on a first save:
  `current_state` from the newest, plus `decisions` and `gotchas`, and a
  `session_log` entry
  `- YYYY-MM-DD | <short HEAD> | bootstrap | Built from <N> ECC sessions`.
  Leave the ECC files in place: `/resume-session` still uses them.
- **No history at all:** nothing to build. Say that `/save` at the end of
  this session starts the memory.
- **No `CLAUDE.md` in the repo:** suggest `/init`. Overview, layout,
  commands and conventions belong there, not in `.memories/`.

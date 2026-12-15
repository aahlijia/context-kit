---
name: save
description: Update this project's memories in .memories/ in place with what this session learned (current state, decisions, gotchas), so /load can restore long-term project context.
argument-hint: "[note about this session]"
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/scripts/memory-context.sh" *)
---

# Save

Fold what this session learned into the project's memory. Long-term
knowledge, updated in place: no dated snapshot files. For a detailed
mid-task handoff, `/save-session` is the separate tool.

Session ID: ${CLAUDE_SESSION_ID}
Note from the user: $ARGUMENTS

## Context (already gathered)

```!
"${CLAUDE_PLUGIN_ROOT}/scripts/memory-context.sh" save
```

That's the repo, memory folder and files, last saved HEAD, commits,
files changed and working-tree changes since, existing decision
headings, the gotcha count, and the current `current_state`. Don't
re-run any of it, and don't Read `current_state`: it's above in full.

## What goes where

Memories live in `<repo>/.memories/<name>.md`:

| Memory | Contents | On save | Committed? |
|---|---|---|---|
| `current_state` | In flight, next steps, blockers, open questions | Rewrite | No (`.gitignore`d) |
| `session_log` | Last 10 saves | Prepend, trim to 10 | No (`.gitignore`d) |
| `decisions` | Dated decisions with why and what was rejected | Append, mark superseded | Yes |
| `gotchas` | Non-obvious traps, each with its fix | Append, drop obsolete, cap ~30 | Yes |
| `<topic>` | Durable notes on one area that fit nowhere else | Edit when it changes | Yes |

**A `STATE:` line above** means this session is in a linked git
worktree. git ignores `current_state` and `session_log`, so a copy
written here would be deleted with the worktree. The `write` and `log`
calls below already put both in the `STATE` folder. Every worktree of
the repo shares them. Keep the in-flight items the copy above holds for
other branches, and name this branch on the ones you add. Everything
else goes in this worktree's `.memories/` as usual and is committed on
its branch.

**A `MEMORY:` line naming the main checkout** means a linked worktree
with no memory checked out (git ignores `.memories/`, or none is
committed). The `write` and `append` calls below already write every
memory in that folder. Keep the other branches' in-flight items as
above.

**Not here:** overview, layout, build/test commands, conventions, and
"definition of done". Those belong in the repo's `CLAUDE.md`, which
Claude Code loads on its own. Also not here: user preferences (native
memory) or anything dekko can derive (signatures, call graphs).

## Process

### 1. Status

- **`STATUS: migrate`** → Read
  `${CLAUDE_PLUGIN_ROOT}/references/migrate-from-serena.md` and follow
  it first, then continue here.
- **`STATUS: first save`** → the first `write` or `append` creates
  `.memories/` and its `.gitignore` (holding `current_state.md` and
  `session_log.md`). Write only the memories this session has real
  content for. Don't pad.

### 2. Review the session

What was built, decided, learned, broken, and what's left. Check it
against the commits, changed files and git status above: they're the
ground truth when this session's context is long or was compacted.
Anything claimed as done should show up there.

### 3. Write

Run every script call below as its own Bash call. Joined to another
command, it no longer matches this skill's allowed-tools and stops for
approval.

Every memory change goes through the script, never Edit or Write: those
stop for approval outside auto mode. To change lines inside a file,
Read it, then send the whole new file with `write NAME`. Check the
`(old -> new lines)` count it prints: a drop you didn't mean is a lost
entry, so write the file again from your Read.

A Bash command over about 10 KB always stops for approval, whatever the
rules say. So a file over ~8 KB goes in parts, each its own call under
8 KB: `write NAME_draft` with the first part, `append NAME_draft` with
each next one, then `promote NAME_draft NAME`, which moves the draft
over the memory in one step and prints the line counts.

- **`current_state`**: rewrite it from the copy above (under ~60
  lines) through the script, no Read first:

  ```bash
  "${CLAUDE_PLUGIN_ROOT}/scripts/memory-context.sh" write current_state <<'EOF'
  ...
  EOF
  ```

  The file it writes:

  ```markdown
  # Current State

  _Last saved: YYYY-MM-DD (session <id>)_

  ## In flight
  - ...

  ## Next steps
  1. ...

  ## Blockers / open questions
  - ...
  ```

  Keep the `## Next steps` and `## Blockers` headings exactly: the
  session-start digest reads them.

- **`decisions`**: only real choices between options that a future
  session could second-guess, not routine implementation. Check the
  headings above for duplicates. Append new entries at the end, oldest
  first, with `"${CLAUDE_PLUGIN_ROOT}/scripts/memory-context.sh" append
  decisions <<'EOF'`, so the file doesn't have to be read:

  ```markdown
  ### YYYY-MM-DD: <decision in one line>
  - **Why:** ...
  - **Rejected:** <alternatives and why>, if any were discussed
  ```

  If a new decision reverses an old heading, add
  `**Superseded YYYY-MM-DD:** <what replaced it>` to the old entry with
  a whole-file `write decisions`. **A `FOLD:` line above** means the
  file is past 40 entries: fold the oldest into an `## Earlier decisions
  (summary)` paragraph at the top, keeping dates, until 40 headings are
  left, in the same kind of write. Do both in one write when both apply.

- **`gotchas`**: append one bullet per new trap (symptom plus fix) the
  same way. When the trap shows up as an error message, put the stable
  part of it, copied exactly (case included, 6 to 60 characters, no run
  ids or paths), on an indented line under the bullet, such as
  ``Match: `No space left on device` ``. Join several texts with `or`.
  A hook shows the gotcha whenever that text appears in a failed tool
  call, in subagents too. The script adds an `Added:` date line to each
  new gotcha. Read the file only to remove a gotcha this
  session proved obsolete, or when **a `FOLD:` line for gotchas above**
  says the count is past 30: merge related traps and drop the ones this
  repo no longer hits until 30 are left, then `write gotchas` the whole
  file. The lines under `FOLD:` are the evidence. Keep every trap under
  `STILL BITING`: the hook showed it on a real failure this month.
  Fold the `QUIET` ones first: each has a `Match:` line and no failure
  matched it in 30 days. Move a trap with a `Match:` line to
  `gotchas-archive.md` (`append gotchas-archive`) instead of deleting
  it: the hook still reads it there. Move each one under
  `ARCHIVED BUT BITING` back. A trap you keep keeps its `Match:` and
  `Added:` lines.

- **`<topic>`**: `write <topic>` with the whole file, after a Read when
  it already exists.

- **`session_log`**: don't write it yourself. Run this last, with a
  one-line summary in single quotes (with the user's note if given, and
  a migration if this save did one):

  ```bash
  "${CLAUDE_PLUGIN_ROOT}/scripts/memory-context.sh" log ${CLAUDE_SESSION_ID} '<summary>'
  ```

  It adds the date and HEAD, puts the entry first, keeps the newest 10,
  and prints the line it wrote after `LOGGED:`.

- **Wrong facts**: if this session proved any memory wrong, fix or
  remove it. Stale memory is worse than none.

### 4. Report

A short list of the memories that changed, one line each. No dumps.

If the context above has an `UNCOMMITTED MEMORY:` or `STASHED MEMORY:`
line, end with it: name the files git tracks that this save left
uncommitted (the kit never commits), and any stash that holds memory.

Then, only if relevant:

- **Suggested `CLAUDE.md` updates**: when this session changed or
  established something `CLAUDE.md` should hold (a command, layout,
  convention, done-checklist item), list the exact additions. Edit
  `CLAUDE.md` only if the user says yes.
- **Migration notes**: what was folded, what was left out, and that
  `.serena/memories/` can be deleted once the user has checked.
- **`/save-session`**: suggest it in one line when stopping mid-task with
  lots of in-flight detail.

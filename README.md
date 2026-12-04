# context-kit

Long-term project memory for Claude Code:

- **`/save`** folds what this session learned into `.memories/`, updated
  in place: current state, decisions, gotchas, and a rolling session log.
- **`/load`** reads it back with a git freshness check and gives a short
  brief.
- **A SessionStart hook** puts a short digest (last save, commits
  since, in flight, next steps, blockers) in context automatically, at
  startup and again after `/clear` or compaction. Most sessions need
  nothing more; `/load` adds gotchas, commits and decisions by topic.

It brings back the best part of SuperClaude's `/sc:save` and `/sc:load`:
knowledge that builds up over months instead of a pile of dated
snapshots. The reasoning is in [DESIGN.md](DESIGN.md).

## What's in here

```
context-kit/
├── .claude-plugin/
│   ├── plugin.json
│   └── marketplace.json
├── hooks/hooks.json                  # SessionStart digest
├── scripts/memory-context.sh         # one-pass context gathering (hook, /load, /save)
├── skills/
│   ├── load/SKILL.md
│   └── save/SKILL.md
├── references/migrate-from-serena.md # read only when a migration is needed
├── DESIGN.md
└── README.md
```

No MCP servers. Requires bash and, for the freshness check, git.

## Cost

| When | Tokens | Tool calls |
|---|---|---|
| Always on (two skill descriptions) | ~110 | 0 |
| Session start, repo with memory | ~300-400 digest | 0 |
| Session start, repo without memory | 0 | 0 |
| `/load` | ~1.7k (prompt plus injected memory) | 0, plus extra reads for a topic or `--full` |
| `/save` | ~2.3k (prompt plus injected state and git summary) | 0 reads, a few heredoc writes |

## Install

Clone this repo, then point Claude Code at the clone:

```sh
claude plugin marketplace add /path/to/context-kit
claude plugin install context-kit@context-kit --scope user
```

Coming from session-memory? Remove it first, or both plugins print a
digest at session start:
`claude plugin uninstall session-memory@session-memory`. Your existing
`.memories/` folders work as they are.

Start a new session. `/save` and `/load` should show up. If another
command already uses one of those names, use `/context-kit:save` /
`/context-kit:load`.

Install it as a plugin, not by copying files into `~/.claude/commands/`:
the skills and the hook call the bundled script through
`${CLAUDE_PLUGIN_ROOT}`, which only exists for plugins.

**Updating later:**

```sh
git -C /path/to/context-kit pull
claude plugin marketplace update context-kit
```

### Recommended: one home for project state

Claude Code's native auto memory will happily track project state too,
and then you have two copies drifting apart. Add this to
`~/.claude/CLAUDE.md` so each kind of fact has one home:

```markdown
## Project state lives in .memories/

In a repo with a `.memories/` folder, in-flight work, decisions and
gotchas belong there (maintained by /save). Keep native auto memory to
user preferences, feedback on how to work, and external references.
Overview, layout, commands and conventions belong in the repo's
CLAUDE.md.
```

The rule lives in `CLAUDE.md` only; the digest doesn't repeat it.

## Usage

| Situation | Run |
|---|---|
| First time in a repo | `/context-kit:setup` (interactive: Claude Code asks before each write under `.claude/`) |
| Starting a session | nothing (the digest is automatic), or `/load` for the full brief |
| Starting on one specific area | `/load <topic>` |
| Want every memory | `/load --full` |
| Wrapping up a session | `/save` or `/save <note>` |
| Need the full conversation behind a save | `claude --resume <session ID from session_log>` |

## What's stored where

| File | Holds | In git? |
|---|---|---|
| `current_state.md` | In flight, next steps, blockers | No |
| `session_log.md` | Last 10 saves: date, HEAD, session ID, summary | No |
| `decisions.md` | Dated decisions, why, what was rejected | Yes |
| `gotchas.md` | Traps and their fixes | Yes |
| `<topic>.md` | Durable notes on one area | Yes |

`/save` writes a `.memories/.gitignore` that keeps the two volatile files
out of git. Committing them would conflict on every branch merge, and
they're personal anyway. Decisions and gotchas travel with the repo. Want
all of it private? Add `.memories/` to the repo's own `.gitignore`.

Overview, layout, build commands and conventions **aren't** stored here.
They belong in `CLAUDE.md`, which Claude Code loads on its own. When a
session changes one of those, `/save` suggests the `CLAUDE.md` edit
rather than duplicating it.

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

- **ECC's `/save-session` and `/resume-session`**: detailed per-session
  handoffs. `/load` flags a handoff that's newer than the last save, and
  its bootstrap can build memory from old handoffs.
- **dekko** owns symbols and call graphs, so memory never stores them.

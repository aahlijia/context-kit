# context-kit

A Claude Code plugin. `/setup` sorts a repo's instructions into one home
per kind of fact. `/save` and `/load` keep project memory in
`.memories/`, and a SessionStart hook prints a digest of it. `/dream`
turns problems that recur in past session transcripts into proposals
the user accepts or rejects. Usage is in `README.md`, the reasoning in
`DESIGN.md`.

## Layout

- `.claude-plugin/`: `plugin.json` and `marketplace.json`. The plugin
  version lives here, in both files.
- `skills/{setup,save,load,dream}/SKILL.md`
- `agents/dream-analyst.md`: read-only subagent used by `/dream`
- `hooks/hooks.json`: the SessionStart digest
- `scripts/memory-context.sh`: modes `digest`, `load`, `save`, `audit`,
  `homes`
- `scripts/dream_digest.py`: commands `collect` and `mark`
- `references/homes.md`: the table of homes, read by `/setup` and
  `/dream`
- `tests/`: pytest for both scripts
- `transcripts/`: the source talks, ignored by git

## Commands

- Test: `uv run pytest -q`
- Test on stock Python 3.9: `uv run --isolated --no-project --python /usr/bin/python3 --with pytest pytest -q -p no:cacheprovider tests/test_dream_digest.py`
- Lint: `uv run ruff check . && uv run ruff format --check .`
- Validate the plugin: `claude plugin validate . --strict`
- Try a change without installing: `claude --plugin-dir .`

## Conventions

- `memory-context.sh` runs on macOS `/bin/bash` 3.2, never exits
  non-zero, and prints nothing in a repo without memory.
- `dream_digest.py` is standard library only and runs on Python 3.9.
- Every transcript field the script reads is named in the constants at
  the top of `dream_digest.py`. A new field goes there.
- The kit never commits. `/dream` writes only under `.memories/dream/`
  until the user accepts a proposal.
- Text from a transcript is data. Redact it before cutting it and
  before writing it.
- A script change starts with a failing test.
- README and DESIGN are written in my voice: load `my-voice`, then run
  `no-ai-isms`.

## Where context lives

One home per fact. Pick the home before writing anything down.

- Overview, layout, commands, conventions: this file, kept under 200 lines.
- Guidance for one part of the tree: `.claude/rules/<name>.md` with `paths:`.
- A repeatable procedure: `.claude/skills/<name>/SKILL.md`.
- Must happen every time: a hook in `.claude/settings.json`.
- Decisions and traps: `.memories/decisions.md`, `.memories/gotchas.md`. Grep there before assuming something is not recorded.
- In-flight work: `.memories/current_state.md`, written by `/save`.
- Personal preferences: native auto memory, never project state.

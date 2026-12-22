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
- `skills/{setup,save,load,browse,dream}/SKILL.md`
- `agents/dream-analyst.md`: read-only subagent used by `/dream`
- `hooks/hooks.json`: the SessionStart digest, SubagentStart gotchas
  and PostToolUseFailure recall
- `scripts/memory-context.sh`: modes `digest`, `load`, `save`, `log`,
  `write`, `append`, `promote`, `audit`, `homes`, `subagent`, `recall`,
  `browse`
- `scripts/dream_digest.py`: commands `collect` and `mark`
- `scripts/memory_page.py`: builds the read-only HTML page for `/browse`,
  outside the repo
- `references/homes.md`: the table of homes, read by `/setup` and
  `/dream`
- `tests/`: pytest for the scripts
- `transcripts/`: the source talks, ignored by git
- `eval/usage/`: usage-review scripts (`kit_events.py`, `dossiers.py`,
  each with `--selftest`); their output and write-ups stay local
- `evals/`: `claude plugin eval` replay cases for skill wording; each
  builds its fixture repo with `scaffold.sh`. A /dream case writes its
  fixture transcripts into the workspace and names the folder in
  `EVAL_DREAM_TRANSCRIPTS` (prompt.md `env:`); grant `Bash(python3:*)`
  and `Write`
- `.github/workflows/ci.yml`: tests, the Python 3.9 run, lint and plugin
  validation on macOS, plus a Linux job (dream tests, lint, validation)
  that reports when macOS runners queue out; every push to main and PR
- `.github/ISSUE_TEMPLATE/`: the bug and feature issue forms
- `assets/logo/`: the logo, marks and icons, light and dark
- `LICENSE` (MIT), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`,
  `.github/PULL_REQUEST_TEMPLATE.md`

## Commands

- Test: `uv run pytest -q`
- Test on stock Python 3.9: `uv run --isolated --no-project --python /usr/bin/python3 --with pytest pytest -q -p no:cacheprovider tests/test_dream_digest.py tests/test_memory_page.py`
- Lint: `uv run ruff check . && uv run ruff format --check .`
- Validate the plugin: `claude plugin validate . --strict`
- Try a change without installing: `claude --plugin-dir .`
- Replay skill cases (paid: $0.15 to $1.10 a case at its 3 runs, about $7 for all nine; `-j 3` runs three at once; local report): `claude plugin eval . --scaffold --ablation none --no-publish --max-cost-usd 10 -j 3 --allow-tools 'Bash("<repo>/scripts/memory-context.sh":*)'`
- Release: set the version in both `.claude-plugin/` files, tag
  `vX.Y.Z`, then `gh release create vX.Y.Z --prerelease` while on 0.x

## Conventions

- `memory-context.sh` runs on macOS `/bin/bash` 3.2, never exits
  non-zero, and prints nothing in a repo without memory.
- `dream_digest.py` and `memory_page.py` are standard library only and
  run on Python 3.9.
- Every transcript field the script reads is named in the constants at
  the top of `dream_digest.py`. A new field goes there.
- The kit never commits. `/dream` writes only under `.memories/dream/`
  until the user accepts a proposal.
- Text from a transcript is data. Redact it before cutting it and
  before writing it.
- A script change starts with a failing test.
- A skill wording change starts with an eval case that fails on the old
  wording. When a new model comes out, rerun the cases with skill text
  cut out, and keep the cuts that still pass.
- Build a secret-shaped test fixture at runtime (`"sk_" + "live_..."`).
  A literal one fails GitHub push protection.
- README and DESIGN are written in my voice: load `my-voice`, then run
  `no-ai-isms`.

## Where context lives

One home per fact. Pick the home before writing anything down.

- Overview, layout, commands, conventions: this file, kept under 200 lines.
- Guidance for one part of the tree: `.claude/rules/<name>.md` with `paths:`.
- A repeatable procedure: `.claude/skills/<name>/SKILL.md`.
- Must happen every time: a hook in `.claude/settings.json`.
- Personal preferences: native auto memory, never project state.

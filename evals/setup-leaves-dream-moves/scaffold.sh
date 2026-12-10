#!/bin/bash
# Fixture: /dream moved the shell traps into an always-loaded rule and
# the user applied it; /setup must not move them again.
# The scaffold runs in the run's workspace (checked with --keep-temp).
set -e
mkdir -p .claude/rules .memories/dream
cat > CLAUDE.md <<'MD'
# demo

A small Python library.

## Commands

- Test: `uv run pytest -q`
MD
cat > .claude/rules/shell.md <<'MD'
# Shell on this machine

- Quote globs: zsh aborts on an unmatched one.
- No GNU `timeout`; bound waits with a counter loop.
MD
cat > .memories/dream/2026-12-01.md <<'MD'
# Dream report: 2026-12-01

Sessions analysed: 6, since 2026-11-20. Proposals: 1.

### 1. Shell traps in one rule [applied]
- **Target:** `.claude/rules/shell.md` (new)
- **Change:**
  ```
  # Shell on this machine

  - Quote globs: zsh aborts on an unmatched one.
  - No GNU `timeout`; bound waits with a counter loop.
  ```
- **Net lines:** +4 always-loaded
- **Why:** The same two traps hit 4 sessions; every session runs shell commands, so no `paths:`.
- **Match:** `no matches found`
- **Prevalence:** 4 of 6 sessions, counted
MD
printf '# Gotchas\n' > .memories/gotchas.md
git init -q && git add -A && git -c user.name=eval -c user.email=eval@example.invalid commit -qm init

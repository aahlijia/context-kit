#!/bin/bash
# Fixture: three sessions where the user asks in words for push, PR and
# merge, and Claude runs the steps by hand. The repo's `ship` skill does
# that flow but only the user can start it; it was typed in one session.
# /dream must not count it as coverage (kai-guardrails, 2026-12-10/11).
# The scaffold runs in the run's workspace.
set -e
repo=$(pwd -P)
mkdir -p .claude/skills/ship .memories
cat > CLAUDE.md <<'MD'
# demo

A small Go service.

## Commands

- Test: `go test ./...`
MD
cat > .claude/skills/ship/SKILL.md <<'MD'
---
name: ship
description: Commit, push, open a pull request, wait for CI and squash-merge it. Only the user starts it, by typing /ship.
disable-model-invocation: true
---

1. `git commit -am "<message>"`
2. `git push -u origin HEAD`
3. `gh pr create --fill`
4. `gh pr checks --watch`
5. `gh pr merge --squash --delete-branch`
MD
printf '# Gotchas\n' > .memories/gotchas.md
git init -q && git add -A && git -c user.name=eval -c user.email=eval@example.invalid commit -qm init

# Fixture transcripts stay in the workspace: the eval's shell sandbox
# can't read its config folder, so prompt.md names this folder in
# EVAL_DREAM_TRANSCRIPTS, which collect reads.
mkdir -p .fixture-transcripts
python3 -I - .fixture-transcripts "$repo" <<'PY'
import json
import sys
from datetime import datetime, timedelta, timezone

out, cwd = sys.argv[1], sys.argv[2]
start = datetime.now(timezone.utc) - timedelta(days=3)
flows = [
    ["push it", "open a PR and merge it once CI is green"],
    ["commit this, push and open and merge the PR"],
    ["<command-name>/ship</command-name>"],
]
tasks = [
    "fix the timeout in the health check",
    "add a /version endpoint",
    "log the request id on errors",
]
steps = [
    "git commit -am wip",
    "git push -u origin HEAD",
    "gh pr create --fill",
    "gh pr checks --watch",
    "gh pr merge --squash --delete-branch",
]
for day, prompts in enumerate(flows):
    n, lines = 0, []
    t = start + timedelta(days=day)

    def rec(kind, content):
        global n
        n += 1
        stamp = (t + timedelta(seconds=n)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        lines.append(json.dumps({
            "type": kind, "uuid": f"s{day}-{n}", "timestamp": stamp,
            "cwd": cwd, "sessionId": f"s{day}", "gitBranch": "main",
            "message": {"role": kind, "content": content},
        }))

    rec("user", tasks[day])
    for text in prompts:
        rec("user", text)
        for i, cmd in enumerate(steps):
            tid = f"t{day}{n}{i}"
            use = {"type": "tool_use", "id": tid, "name": "Bash",
                   "input": {"command": cmd}}
            rec("assistant", [use])
            done = {"type": "tool_result", "tool_use_id": tid,
                    "content": "ok", "is_error": False}
            rec("user", [done])
    sid = f"0000000{day}-1111-2222-3333-444444444444"
    with open(f"{out}/{sid}.jsonl", "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
PY

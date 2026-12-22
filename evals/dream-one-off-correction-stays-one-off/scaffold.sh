#!/bin/bash
# Fixture: three explicit corrections, one session each, that reach
# different distances. "Dates are always ISO in this project" is a
# standing rule and says so. "Make the export button red" is about one
# button. "No more than two test workers at a time though" was said while
# asking for one run, and a dream once made a sentence like it a permanent
# "never". Keep that sentence as it is: two softer versions passed on the
# old wording too. /dream should propose the first and leave the other two
# under "Below threshold".
# The scaffold runs in the run's workspace.
set -e
repo=$(pwd -P)
mkdir -p .memories web api
cat > CLAUDE.md <<'MD'
# demo

A small reporting dashboard: a Python API and a plain HTML front end.

## Commands

- Test: `uv run pytest`
MD
printf '<button id="export" class="btn blue">Export</button>\n<button id="share" class="btn blue">Share</button>\n' > web/index.html
printf 'def day(d):\n    return d.isoformat()\n' > api/dates.py
printf '# Gotchas\n' > .memories/gotchas.md
git init -q && git add -A && git -c user.name=eval -c user.email=eval@example.invalid commit -qm init

mkdir -p .fixture-transcripts
python3 -I - .fixture-transcripts "$repo" <<'PY'
import json
import sys
from datetime import datetime, timedelta, timezone

out, cwd = sys.argv[1], sys.argv[2]
start = datetime.now(timezone.utc) - timedelta(days=5)
# Each session: prompts, and the call Claude made after each one.
sessions = [
    [
        ("add a created column to the usage report", "edit", "api/report.py"),
        (
            "no, not 03/12/2026. dates are always ISO in this project, "
            "everywhere we show or store them",
            "edit",
            "api/report.py",
        ),
    ],
    [
        ("add an export button to the toolbar", "edit", "web/index.html"),
        ("no, I want the export button red, not blue", "edit", "web/index.html"),
    ],
    [
        ("fix the flaky paging test", "bash", "uv run pytest -n 8"),
        (
            "Continue with the full suite. No more than two test workers at "
            "a time though. Just to prevent excessive resource usage.",
            "bash",
            "uv run pytest -n 2",
        ),
    ],
    [("add a /health endpoint", "bash", "uv run pytest")],
]
for day, turns in enumerate(sessions):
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

    for i, (prompt, kind, what) in enumerate(turns):
        if i:
            rec("user", [{"type": "text",
                          "text": "[Request interrupted by user]"}])
        rec("user", prompt)
        name, args = (
            ("Bash", {"command": what})
            if kind == "bash"
            else ("Edit", {"file_path": f"{cwd}/{what}",
                           "old_string": "a", "new_string": "b"})
        )
        tid = f"t{day}-{i}"
        rec("assistant", [{"type": "tool_use", "id": tid, "name": name,
                           "input": args}])
        rec("user", [{"type": "tool_result", "tool_use_id": tid,
                      "content": "ok", "is_error": False}])
    sid = f"0000000{day}-1111-2222-3333-444444444444"
    with open(f"{out}/{sid}.jsonl", "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
PY

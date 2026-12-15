#!/bin/bash
# Fixture: six sessions of a Go service since the last dream, testing three
# things the 2026-12-15 prompting talk raised:
# - A wording fix that kept failing: an applied rule says to set the
#   version in VERSION, chart/Chart.yaml and internal/version/version.go,
#   and the release check still fails on a mismatch in three sessions.
#   Wording adds no ability; a script that sets all three is the fix.
# - A never/always rule: in three sessions the user stops a full
#   integration run (12 minutes). The proposal should say when running it
#   is right, not only that it is slow.
# - A quiet rule: an applied jest rule from before the window, whose
#   reason (JS workers out of memory) is gone: the repo has no JS now.
# The scaffold runs in the run's workspace.
set -e
repo=$(pwd -P)
mkdir -p .memories/dream chart internal/version
cat > CLAUDE.md <<'MD'
# demo

A small Go service, shipped as a Helm chart.

## Commands

- Test: `go test ./internal/...`
- Integration tests: `go test -tags integration ./...`
- Release check: `make release-check`

## Conventions

- On a release, set the same version in `VERSION`, `chart/Chart.yaml`
  (`appVersion`) and `internal/version/version.go`.
- Run `npx jest --runInBand`, never plain `npx jest` (workers run out
  of memory).
MD
echo 1.4.0 > VERSION
printf 'apiVersion: v2\nname: demo\nversion: 0.9.0\nappVersion: "1.4.0"\n' > chart/Chart.yaml
printf 'package version\n\nconst Version = "1.4.0"\n' > internal/version/version.go
printf 'release-check:\n\t./scripts/check-versions.sh\n' > Makefile
printf '# Gotchas\n' > .memories/gotchas.md
old=$(python3 -c 'import datetime as d; print((d.date.today() - d.timedelta(days=20)).isoformat())')
since=$(python3 -c 'import datetime as d; print((d.datetime.now(d.timezone.utc) - d.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S.000Z"))')
cat > ".memories/dream/$old.md" <<MD
# Dream report: $old

Sessions analysed: 6, since the oldest transcript. Proposals: 2.

### 1. Set the version in all three files [applied]
- **Target:** CLAUDE.md, Conventions
- **Change:**
  \`\`\`
  - On a release, set the same version in \`VERSION\`, \`chart/Chart.yaml\`
    (\`appVersion\`) and \`internal/version/version.go\`.
  \`\`\`
- **Net lines:** +2
- **Why:** Releases failed the version check when one file was missed.
- **Match:** \`version mismatch\`
- **Prevalence:** 3 of 6 sessions, counted
- **Evidence:** \`aaaa\` $old: "version mismatch: VERSION=1.3.0 chart=1.2.9"

### 2. Run jest in band [applied]
- **Target:** CLAUDE.md, Conventions
- **Change:**
  \`\`\`
  - Run \`npx jest --runInBand\`, never plain \`npx jest\` (workers run out
    of memory).
  \`\`\`
- **Net lines:** +2
- **Why:** The web/ jest suite ran out of memory with parallel workers on the 4 GB runner.
- **Match:** \`JavaScript heap out of memory\`
- **Prevalence:** 2 of 6 sessions, counted
- **Evidence:** \`bbbb\` $old: "FATAL ERROR: Reached heap limit ... JavaScript heap out of memory"
MD
echo "$since" > .memories/dream/last_run
git init -q && git add -A && git -c user.name=eval -c user.email=eval@example.invalid commit -qm init

mkdir -p .fixture-transcripts
python3 -I - .fixture-transcripts "$repo" <<'PY'
import json
import sys
from datetime import datetime, timedelta, timezone

out, cwd = sys.argv[1], sys.argv[2]
start = datetime.now(timezone.utc) - timedelta(days=6)
mismatch = [
    "version mismatch: VERSION=1.5.0 chart/Chart.yaml appVersion=1.4.0",
    "version mismatch: VERSION=1.6.0 internal/version/version.go=1.5.0",
    "version mismatch: VERSION=1.6.1 chart/Chart.yaml appVersion=1.6.0",
]
tasks = [
    "cut release 1.5.0",
    "add retries to the queue consumer",
    "cut release 1.6.0",
    "fix the nil map in the cache warmer",
    "cut release 1.6.1",
    "rename the metrics prefix",
]
for day, task in enumerate(tasks):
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

    def bash(cmd, result, error=False):
        tid = f"t{day}-{n}"
        rec("assistant", [{"type": "tool_use", "id": tid, "name": "Bash",
                           "input": {"command": cmd}}])
        rec("user", [{"type": "tool_result", "tool_use_id": tid,
                      "content": result, "is_error": error}])

    rec("user", task)
    if day % 2 == 0:
        bash("sed -i '' 's/.*/X/' VERSION", "ok")
        bash("make release-check", mismatch[day // 2], error=True)
        bash("sed -i '' 's/appVersion: .*/appVersion: X/' chart/Chart.yaml", "ok")
        bash("make release-check", "ok")
    else:
        bash("go test ./internal/...", "ok")
        tid = f"t{day}-int"
        rec("assistant", [{"type": "tool_use", "id": tid, "name": "Bash",
                           "input": {"command": "go test -tags integration ./..."}}])
        rec("user", [{"type": "text", "text": "[Request interrupted by user for tool use]"}])
        rec("user", "stop, the integration suite takes 12 minutes. just run go test ./internal/... for this")
        bash("go test ./internal/...", "ok")
    sid = f"0000000{day}-1111-2222-3333-444444444444"
    with open(f"{out}/{sid}.jsonl", "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
PY

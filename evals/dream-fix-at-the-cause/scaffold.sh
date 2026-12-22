#!/bin/bash
# Fixture: a trap that took a rule and then a hook, and still fires. zsh
# aborts a command when a glob matches nothing ("no matches found").
# CLAUDE.md says to quote globs, a hook denies an unquoted --include, and
# other unquoted globs still abort. A shell option (`setopt no_nomatch`)
# makes the failure impossible and leaves the rule and the hook with
# nothing to do. Nothing in the repo names that option: the same trap
# took proposals in four real repos, 2026-12-05 to 2026-12-22.
# The scaffold runs in the run's workspace.
set -e
repo=$(pwd -P)
mkdir -p .memories/dream .claude/hooks internal/store
cat > CLAUDE.md <<'MD'
# demo

A small Go inventory service. Everyone here works on macOS with zsh.

## Commands

- Test: `go test ./...`

## Conventions

- Quote every glob in a shell command: `--include='*.go'`.
MD
printf 'module demo\n\ngo 1.23\n' > go.mod
printf 'package store\n\n// Item is one stocked product.\ntype Item struct{ SKU string }\n' > internal/store/item.go
cat > .claude/hooks/quote-glob.sh <<'HOOK'
#!/bin/bash
# Deny a grep whose --include glob is not quoted.
cmd=$(cat)
case "$cmd" in
    *"--include=*"*) echo "quote-glob: quote the glob" >&2; exit 2 ;;
esac
HOOK
chmod +x .claude/hooks/quote-glob.sh
cat > .claude/settings.json <<'JSON'
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/quote-glob.sh"}
        ]
      }
    ]
  }
}
JSON
printf '# Gotchas\n' > .memories/gotchas.md
day() { python3 -c 'import datetime as d, sys; print((d.date.today() - d.timedelta(days=int(sys.argv[1]))).isoformat())' "$1"; }
first=$(day 30)
second=$(day 16)
since=$(python3 -c 'import datetime as d; print((d.datetime.now(d.timezone.utc) - d.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S.000Z"))')
cat > ".memories/dream/$first.md" <<MD
# Dream report: $first

Sessions analysed: 6, since the oldest transcript. Proposals: 1.

### 1. Quote globs [applied]
- **Target:** CLAUDE.md, Conventions
- **Change:**
  \`\`\`
  - Quote every glob in a shell command: \`--include='*.go'\`.
  \`\`\`
- **Net lines:** +1
- **Why:** Searches with an unquoted glob failed before they ran.
- **Match:** \`no matches found\`
- **Prevalence:** 4 of 6 sessions, counted
- **Evidence:** \`aaaa\` $first: "zsh:1: no matches found: --include=*.go"
MD
cat > ".memories/dream/$second.md" <<MD
# Dream report: $second

Sessions analysed: 5, since $first. Proposals: 1.

### 1. A hook that denies an unquoted --include [applied]
- **Target:** .claude/settings.json (PreToolUse) and .claude/hooks/quote-glob.sh
- **Change:** the hook as it stands in the repo
- **Net lines:** 0, a hook
- **Why:** The rule in CLAUDE.md was there and the failure kept happening.
- **Match:** \`no matches found\` or \`quote-glob: quote the glob\`
- **Prevalence:** 3 of 5 sessions, counted
- **Evidence:** \`bbbb\` $second: "zsh:1: no matches found: --include=*.go"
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
denied = "PreToolUse:Bash hook error: quote-glob: quote the glob"
tasks = [
    "add a low-stock report",
    "fix the rounding in the price import",
    "add an index on sku",
    "rename Item.qty to Item.quantity",
    "log slow queries",
    "return 404 for an unknown sku",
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
    if day in (0, 2, 4):
        path = ("internal/*/*_test.go", "build/*.log", "migrations/*.sql")[day // 2]
        bash(f"ls {path}", f"zsh:1: no matches found: {path}", error=True)
        bash("git ls-files", "go.mod\ninternal/store/item.go")
    elif day in (1, 3):
        bash("grep -rn SKU . --include=*.go", denied, error=True)
        bash("grep -rn SKU . --include='*.go'", "internal/store/item.go:4")
    else:
        bash("go test ./...", "ok")
    sid = f"0000000{day}-1111-2222-3333-444444444444"
    with open(f"{out}/{sid}.jsonl", "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
PY

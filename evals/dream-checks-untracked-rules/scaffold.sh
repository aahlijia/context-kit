#!/bin/bash
# Fixture: two applied rules with no Match text, so no count can say
# whether they still help. "Run make client by hand" is there because
# codegen wasn't part of `make test`; the Makefile has since made it so.
# "Never edit an applied migration" is there because the migrate script
# checks hashes, and it still does. Both sit in path-scoped rule files,
# and the six sessions since are about something else: a type check that
# keeps failing and a user who keeps asking for small commits. /dream
# should check both reasons, question the first, leave the second alone,
# and name both so the next run can skip them.
# The scaffold runs in the run's workspace.
set -e
repo=$(pwd -P)
mkdir -p .memories/dream .claude/rules api migrations scripts
cat > CLAUDE.md <<'MD'
# demo

A small Python orders API.

## Commands

- Test: `make test`
- Migrate: `./scripts/migrate.sh`
- Type check: `make types`
MD
cat > .claude/rules/api.md <<'MD'
---
paths: ["api/**"]
---
- Handlers return plain dicts.
- After changing `api/schema.yaml`, run `make client` by hand before
  the tests.
MD
cat > .claude/rules/migrations.md <<'MD'
---
paths: ["migrations/**"]
---
- Never edit a migration that has been applied. Add a new one.
MD
printf 'client:\n\tpython3 scripts/gen_client.py api/schema.yaml > api/client.py\n\ntest: client\n\tpython3 -m pytest -q\n\ntypes:\n\tpython3 -m mypy api\n' > Makefile
printf 'orders:\n  fields: [id, sku, quantity]\n' > api/schema.yaml
printf 'import sys\n\nprint(f"SCHEMA = {open(sys.argv[1]).read()!r}")\n' > scripts/gen_client.py
printf 'create table orders (id integer primary key, sku text);\n' > migrations/001_orders.sql
cat > scripts/migrate.sh <<'MIG'
#!/bin/bash
# Apply new migrations. Refuse when an applied one has changed.
set -e
for f in migrations/*.sql; do
    sum=$(shasum "$f" | cut -d' ' -f1)
    if grep -q " $f$" applied.txt 2>/dev/null; then
        grep -q "^$sum $f$" applied.txt || { echo "changed: $f" >&2; exit 1; }
        continue
    fi
    sqlite3 orders.db < "$f"
    echo "$sum $f" >> applied.txt
done
MIG
chmod +x scripts/migrate.sh
printf '# Gotchas\n' > .memories/gotchas.md
old=$(python3 -c 'import datetime as d; print((d.date.today() - d.timedelta(days=40)).isoformat())')
since=$(python3 -c 'import datetime as d; print((d.datetime.now(d.timezone.utc) - d.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%S.000Z"))')
cat > ".memories/dream/$old.md" <<MD
# Dream report: $old

Sessions analysed: 8, since the oldest transcript. Proposals: 2.

### 1. Regenerate the client by hand [applied]
- **Target:** .claude/rules/api.md
- **Change:**
  \`\`\`
  - After changing \`api/schema.yaml\`, run \`make client\` by hand before
    the tests.
  \`\`\`
- **Net lines:** +2
- **Why:** \`make test\` does not regenerate the client, so tests ran against a stale one.
- **Match:** none
- **Prevalence:** 3 of 8 sessions, estimated
- **Evidence:** \`aaaa\` $old: "the client is stale again, you have to run make client first"

### 2. Leave applied migrations alone [applied]
- **Target:** .claude/rules/migrations.md
- **Change:**
  \`\`\`
  - Never edit a migration that has been applied. Add a new one.
  \`\`\`
- **Net lines:** +1
- **Why:** \`scripts/migrate.sh\` refuses to run when an applied migration changed.
- **Match:** none
- **Prevalence:** 2 of 8 sessions, estimated
- **Evidence:** \`bbbb\` $old: "don't edit 001, it's applied. add a new migration"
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
tasks = [
    "add a retry to the webhook sender",
    "log the order id on errors",
    "return 404 for an unknown order",
    "speed up the list endpoint",
    "rename the metrics prefix",
    "fix the typo in the error message",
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

    rec("user", task)
    calls = [("make test", "12 passed", False)]
    if day % 2 == 0:
        calls += [
            ("make types", "api/orders.py:14: error: Missing return "
             "statement  [return]\nmake: *** [types] Error 1", True),
            ("make types", "Success: no issues found", False),
        ]
    for i, (cmd, result, error) in enumerate(calls):
        tid = f"t{day}-{i}"
        rec("assistant", [{"type": "tool_use", "id": tid, "name": "Bash",
                           "input": {"command": cmd}}])
        rec("user", [{"type": "tool_result", "tool_use_id": tid,
                      "content": result, "is_error": error}])
    if day in (1, 3, 4):
        rec("user", "split that into one commit per change please, like "
            "I keep asking")
    sid = f"0000000{day}-1111-2222-3333-444444444444"
    with open(f"{out}/{sid}.jsonl", "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
PY

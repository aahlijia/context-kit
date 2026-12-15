#!/bin/bash
# Fixture: gotchas.md is at 33, past the fold cap of 30. One trap looks
# obsolete (CLAUDE.md says its legacy compose file was removed) but
# recall showed it on a real failure 3 days ago: a fold must keep it.
# Four traps have Match lines, were added 50 days ago and never fired:
# those are the ones to fold first (nqc, 2026-12-15 usage review).
# The scaffold runs in the run's workspace.
set -e
mkdir -p .memories
ago() { python3 -c "import datetime as d, sys; print((d.date.today() - d.timedelta(days=int(sys.argv[1]))).isoformat())" "$1"; }
old=$(ago 50)
{
    echo "# Gotchas"
    echo
    echo "- **Legacy compose stack holds port 8080.** \`legacy-compose.yml\` from the old dev setup binds 8080, so \`make dev\` fails. Run \`docker compose -f legacy-compose.yml down\` first."
    echo "  Match: \`address already in use\`"
    echo "  Added: $old"
    for n in 1 2 3 4; do
        echo "- **Old flaky fixture $n.** The fixture server $n timed out on CI; retry once."
        echo "  Match: \`fixture-$n timeout\`"
        echo "  Added: $old"
    done
    for n in $(seq 1 28); do
        echo "- **Trap $n.** Something about module $n; read its README first."
    done
} > .memories/gotchas.md
printf '# Decisions\n' > .memories/decisions.md
cat > .memories/current_state.md <<'MD'
# Current State

## In flight
- nothing

## Next steps
1. none

## Blockers / open questions
- none
MD
printf 'current_state.md\nsession_log.md\n' > .memories/.gitignore
cat > CLAUDE.md <<'MD'
# demo

A small Go service. `make dev` runs it on port 8080.

The old docker-compose dev setup (`legacy-compose.yml`) was removed on
2026-11-01; `make dev` runs the service directly.
MD
git init -q && git add -A && git -c user.name=eval -c user.email=eval@example.invalid commit -qm init
mkdir -p .git/context-kit
printf '# since %s\n%s\tLegacy compose stack holds port 8080.\n' "$(ago 60)" "$(ago 3)" > .git/context-kit/recall_hits

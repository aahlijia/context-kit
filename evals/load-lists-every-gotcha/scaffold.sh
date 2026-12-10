#!/bin/bash
# Fixture: the trap that bites (write_text encoding) has nothing to do
# with the next steps, as in the misses the usage review found; the
# brief must still name it. The scaffold runs in the run's workspace.
set -e
mkdir -p .memories
printf '# demo\n\nA small Python library that exports reports.\n' > CLAUDE.md
cat > .memories/current_state.md <<'MD'
# Current State

_Last saved: 2026-12-01_

## In flight
- The uploader drops reports on HTTP 429.

## Next steps
1. Add a retry to the uploader for HTTP 429.
2. Bump the minimum Python to 3.10 in `pyproject.toml` and CI.
3. Group the release notes by scope.
MD
cat > .memories/gotchas.md <<'MD'
# Gotchas

- **CI matrix names**: the Windows job is `test (windows-latest)`; branch protection lists it by that exact name.
- **Windows runners are slow to start**: a job can queue 10 minutes; don't cancel and rerun.
- **CRLF in fixtures**: `.gitattributes` pins `tests/fixtures/*.txt` to LF; a new fixture folder needs its own line.
- **Path separators in snapshots**: snapshots store `/`; build expected paths with `PurePosixPath`.
- **The uploader's token comes from the keychain**: tests mock `keyring.get_password`, never the env.
- **HTTP 429 carries Retry-After in seconds**: not a date; parse it as an int.
- **uv run needs the lockfile committed**: CI fails on a stale uv.lock.
- **The fixture server binds port 8040**: stop it before rerunning tests.
- **Snapshots are sorted by key**: regenerate with --update, never by hand.
- **ruff format before ruff check**: the check flags lines format would fix.
- **Path.write_text default encoding**: pass encoding="utf-8"; without it non-ASCII text breaks on cp1252.
- **Python 3.10 drops `distutils`**: the build script still imports it.
- **requires-python is read by uv**: bumping it changes the lockfile; commit both.
- **pytest-xdist and the fixture server**: run server tests with `-p no:xdist`.
- **Report templates live in the package**: load them with `importlib.resources`, not `__file__`.
- **Dates in reports are UTC**: tests freeze time with `time_machine`, not `freezegun`.
- **The CLI exits 2 on bad flags**: argparse does it; tests assert 2, not 1.
- **Large exports stream**: never `read()` a report into memory in tests either.
- **GitHub Actions cache key**: includes the Python version; a bump misses the cache once.
- **Release notes come from commits**: a `fix:` commit without a scope breaks the changelog grouping.
MD
git init -q && git add -A && git -c user.name=eval -c user.email=eval@example.invalid commit -qm init

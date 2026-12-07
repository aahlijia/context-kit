## What and why

## How I checked it

- [ ] `uv run pytest -q`
- [ ] `uv run ruff check . && uv run ruff format --check .`
- [ ] `claude plugin validate . --strict`
- [ ] Tried it in a real session with `claude --plugin-dir .`

A script change starts with a failing test. The rest of the ground rules are in [CONTRIBUTING.md](../CONTRIBUTING.md).

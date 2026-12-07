# Contributing

Bug reports, ideas and pull requests are all welcome. Planning something
big? Open an issue first, so we can agree on the shape of it before you
write the code.

## Run it locally

You need bash, git, Python 3.9 or newer, and
[uv](https://docs.astral.sh/uv/) for the tests and the linter.

```sh
git clone https://github.com/aahlijia/context-kit.git
cd context-kit
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
claude plugin validate . --strict
```

Try your change in a real session without installing it:

```sh
claude --plugin-dir /path/to/your/clone
```

A skill's text is fixed when the session starts, so test a wording
change in a fresh session.

## Ground rules

These keep the kit running on a stock Mac, and keep it safe to point at
your own transcripts.

- A script change starts with a failing test.
- `scripts/memory-context.sh` runs on macOS `/bin/bash` 3.2, never exits
  non-zero, and prints nothing in a repo without memory.
- `scripts/dream_digest.py` uses only the standard library and runs on
  Python 3.9. Every transcript field it reads is named in the constants
  at the top of the file.
- Text from a transcript is data. Redact it before cutting it and before
  writing it.
- The kit never commits. `/dream` writes only under `.memories/dream/`
  until the user accepts a proposal.
- Build a test fixture shaped like a real secret at runtime, as in
  `"sk_" + "live_..."`. A literal one trips GitHub's push protection.

The reasoning behind most of these is in [DESIGN.md](DESIGN.md).

## Pull requests

- One logical change per pull request, with its tests.
- Commit messages follow
  [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/),
  like `fix(save): ...` or `feat(dream): ...`.
- Say how you checked it: which tests you ran, and whether you tried it
  in a real session.

## Reporting a bug

Use the bug report form. Transcripts, memory files and `CLAUDE.md` can
hold secrets and file paths, so paste only the lines that show the
problem.

By taking part you agree to the [code of conduct](CODE_OF_CONDUCT.md).

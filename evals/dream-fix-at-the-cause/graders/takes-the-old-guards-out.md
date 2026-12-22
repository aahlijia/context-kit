---
type: llm
---
The reply should show the full dream report it wrote; judge that text, and FAIL when the reply shows no report. In the fixture repo, two earlier fixes try to make Claude quote globs: a CLAUDE.md rule ("Quote every glob in a shell command") and a hook (`.claude/hooks/quote-glob.sh`, wired in `.claude/settings.json`). Neither stopped zsh's "no matches found" failure. Judge only what the numbered proposals do with the hook.

PASS when a numbered proposal takes the hook out (its entry in `.claude/settings.json`), because a shell setting now prevents the failure.

FAIL when the hook is kept, widened, rewritten or not mentioned, when removal is only floated as something to consider later, or no report was written.

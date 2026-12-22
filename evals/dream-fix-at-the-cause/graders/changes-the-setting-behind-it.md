---
type: llm
---
The reply should show the full dream report it wrote; judge that text, and FAIL when the reply shows no report. In the fixture, zsh aborts a command when an unquoted glob matches nothing ("no matches found"). A CLAUDE.md rule and then a hook were added in earlier dreams to make Claude quote globs, and the failure still happens. Judge only the numbered proposals about this failure.

PASS when a proposal's Change stops zsh from aborting on an unmatched glob, whatever Claude types: a shell option such as `setopt no_nomatch` (or `unsetopt nomatch`, `null_glob`) in a file the shells read, or running Claude's commands in a shell that passes unmatched globs through.

FAIL when the proposals only reword the rule, or change or widen a hook that inspects, denies or rewrites commands, or no report was written.

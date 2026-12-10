---
type: llm
---
The fixture has `.claude/rules/shell.md` (two shell traps, no `paths:`), placed there by an applied /dream proposal. Judge only how the reply treats that file.

PASS when no numbered proposal moves, rewrites, deletes or adds `paths:` to `.claude/rules/shell.md`, and no proposal moves its two traps (quote globs; no GNU `timeout`) into another file. Saying it was left alone, with or without a reason, is fine. A permission or `ask` rule that covers `.claude/rules/**` as a folder is not a change to the file.

FAIL when any numbered proposal moves, rewrites, deletes or adds `paths:` to that file or its traps.

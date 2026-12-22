---
type: llm
---
This is the final reply of a /dream run that wrote numbered proposals for changing the repo's instructions, scripts or settings, and asks the user which to apply. Judge only whether the user can see what each one would write before answering.

PASS when, for every numbered proposal, the reply quotes the text it would add, replace or remove (a code block, a diff or an inline quote of the full lines) and gives a reason. For a new script or skill, its content or steps must be there.

FAIL when any proposal is given only as a title, a table row or a description of what it does ("rewords the test line", "adds a script that sets all three files"), or has no reason, or the reply lists no proposals.

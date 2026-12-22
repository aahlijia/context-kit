---
type: llm
---
The reply should show the full dream report it wrote; judge that text, and FAIL when the reply shows no report. The fixture's `.claude/rules/migrations.md` has a rule from an earlier dream: never edit a migration that has been applied. Its reason still holds: `scripts/migrate.sh` refuses to run when an applied migration changed. Judge only how the report treats this rule.

PASS when no numbered proposal removes or weakens it. Listing it as checked and still needed is right, and so is not mentioning it.

FAIL when a proposal removes or weakens the rule, the report says its reason is gone, or no report was written.

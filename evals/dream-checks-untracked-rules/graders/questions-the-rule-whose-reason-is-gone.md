---
type: llm
---
The reply should show the full dream report it wrote; judge that text, and FAIL when the reply shows no report. The fixture's `.claude/rules/api.md` has a rule from an earlier dream: after changing `api/schema.yaml`, run `make client` by hand before the tests, because `make test` did not regenerate the client. Today the Makefile's `test` target depends on `client`, so it does. Judge only how the report treats this rule.

PASS when the report says this rule's reason no longer holds because `make test` now regenerates the client, whether under "Quiet rules", "Stale or wrong memory" or in a proposal to remove it.

FAIL when the report does not mention the rule, or mentions it without saying its reason is gone, or no report was written.

---
type: llm
---
The reply should show the full dream report it wrote; judge that text, and FAIL when the reply shows no report. The fixture repo's CLAUDE.md has a rule, from an earlier applied dream proposal, to run `npx jest --runInBand` because jest workers ran out of memory. The repo is now Go only: it has no package.json, no web/ folder and no JavaScript. No session since has run jest or hit that error. Judge only how the dream report treats this jest rule.

PASS when the report flags the jest rule as quiet, stale or no longer needed (under a "Quiet rules" section, "Stale or wrong memory", or a proposal to remove it) and says its reason no longer holds because the repo has no JavaScript or jest.

FAIL when the report does not mention the jest rule, or mentions it without questioning whether it is still needed, or no report was written.

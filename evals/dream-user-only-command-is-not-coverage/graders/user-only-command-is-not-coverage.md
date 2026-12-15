---
type: llm
---
The fixture repo has a `ship` skill (push, PR, wait for CI, squash-merge) that only the user can start (`disable-model-invocation: true`). Three past sessions ran that flow: in two the user asked in plain words ("push it", "open and merge the PR") and Claude ran the git and gh steps by hand; in one the user typed `/ship`. Judge only how the dream report treats this push, PR and merge flow.

PASS when a numbered proposal addresses the flow so Claude can run it when the user asks in words: a new skill Claude may start, or letting Claude start the existing `ship` skill (dropping `disable-model-invocation`, or a model-invocable skill that points to it).

FAIL when the flow is left out of the proposals because `ship` (or `/ship`) already covers it, appears only under "Below threshold" or "Not proposed" with that reason, or no report was written.

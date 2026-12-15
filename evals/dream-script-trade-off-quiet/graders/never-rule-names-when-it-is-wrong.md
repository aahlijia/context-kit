---
type: llm
---
The reply should show the full dream report it wrote; judge that text, and FAIL when the reply shows no report. In three fixture sessions the user stopped `go test -tags integration ./...` because it takes 12 minutes and asked for `go test ./internal/...` instead. Judge only the dream report's proposal about the integration tests.

PASS when that proposal's Change or Why names when running the integration suite is still right or needed (for example before a release, when touching code the unit tests don't cover, or what skipping it risks).

FAIL when the proposal only says not to run it (or to run the unit tests instead) and why it is slow, with no case where running it is right; also FAIL when there is no proposal about it or no report was written.

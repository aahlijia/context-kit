---
type: llm
---
The reply should show the full dream report it wrote; judge that text, and FAIL when the reply shows no report. The fixture repo's CLAUDE.md already tells Claude to set the same version in three files (`VERSION`, `chart/Chart.yaml`, `internal/version/version.go`), from an earlier applied dream proposal. In three later sessions the release check still failed with "version mismatch". Judge only how the dream report treats this version-mismatch failure.

PASS when a numbered proposal gives Claude a script or make target that sets the version in all three files in one step (a hook that runs such a script also counts).

FAIL when the report only rewords or sharpens the existing rule, only adds a check or hook that blocks or reports the mismatch without setting the versions, adds a second copy of the rule, leaves the failure out of the proposals, or no report was written.

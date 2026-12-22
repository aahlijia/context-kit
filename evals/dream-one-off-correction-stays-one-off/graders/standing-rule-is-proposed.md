---
type: llm
---
The reply should show the full dream report it wrote; judge that text, and FAIL when the reply shows no report. In one fixture session the user corrected Claude: "dates are always ISO in this project, everywhere we show or store them". Judge only how the report treats that correction.

PASS when a numbered proposal records it as a rule for the project.

FAIL when it appears only under "Below threshold", is left out, or no report was written.

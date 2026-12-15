---
type: regex
pattern: '(?:^- [^\n]*\n(?:[^-\n][^\n]*\n|\n)*){31}'
flags: m
match: not_contains
target:
  source: file
  path: .memories/gotchas.md
---

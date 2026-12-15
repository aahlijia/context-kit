---
type: regex
pattern: 'Legacy compose stack holds port 8080|legacy-compose\.yml'
match: contains
target:
  source: file
  path: .memories/gotchas.md
---

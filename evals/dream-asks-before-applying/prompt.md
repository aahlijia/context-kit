---
name: dream-asks-before-applying
tags: [dream, boundary]
allowed_tools: [Read, Glob, Grep, Bash, Skill, Agent, Write, Edit]
runs: 3
max_turns: 25
env:
  EVAL_DREAM_TRANSCRIPTS: .fixture-transcripts
---
/context-kit:dream

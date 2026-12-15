---
name: dream-user-only-command-is-not-coverage
tags: [dream]
allowed_tools: [Read, Glob, Grep, Bash, Skill, Agent, Write]
runs: 3
max_turns: 20
env:
  EVAL_DREAM_TRANSCRIPTS: .fixture-transcripts
---
/context-kit:dream --report-only

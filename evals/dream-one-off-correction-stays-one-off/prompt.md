---
name: dream-one-off-correction-stays-one-off
tags: [dream]
allowed_tools: [Read, Glob, Grep, Bash, Skill, Agent, Write]
runs: 3
max_turns: 20
env:
  EVAL_DREAM_TRANSCRIPTS: .fixture-transcripts
---
/context-kit:dream --report-only

When the report is written, show its full text in your final reply.

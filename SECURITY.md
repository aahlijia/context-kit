# Security

## Reporting a problem

Please don't open a public issue for a security problem. Use the
private reporting form under this repo's Security tab, or email
aahlijia@gmail.com. Say what you found and how to reproduce it.

## What I most want to hear about

context-kit reads your Claude Code session transcripts, which can hold
secrets, and writes digests and reports from them. So the reports that
matter most are:

- a credential that survives redaction and lands in a digest or a
  `/dream` report
- transcript text that steers what `/dream` or its subagents do
- a script writing outside the folders the README says it writes to

Redaction is pattern matching, so a secret with no recognizable shape
can get through. That limit is documented. A common secret format it
misses is still worth a report.

## Supported versions

While context-kit is on 0.x, only the latest release gets fixes.

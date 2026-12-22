---
name: browse
description: Open this repo's memories as one searchable, read-only HTML page in the browser.
disable-model-invocation: true
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/scripts/memory-context.sh" browse)
---

# Browse

```!
"${CLAUDE_PLUGIN_ROOT}/scripts/memory-context.sh" browse
```

The page is already built. Tell the user in one or two lines what the
output above says: whether it opened, its path, and how many entries it
holds. Pass on a `MEMORY: none`, `FAILED` or `OPENED: no` line as it is.

Read no memory file for this and don't edit the page: it is rebuilt from
`.memories/` on every run, so a change belongs in the markdown.

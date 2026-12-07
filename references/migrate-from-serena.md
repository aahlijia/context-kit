# Migrate from Serena

Runs once, on the first `/save` in a project that has memories in
`.serena/memories/` but no `.memories/`. Serena memories are plain
Markdown, so this is mostly sorting: what's project state goes to
`.memories/`, what's reference material goes to `CLAUDE.md`, and what's
stale gets dropped.

1. **Read every file** under `.serena/memories/`, subdirectories
   included.

2. **Write every memory with the script**, `memory-context.sh write
   NAME`, as in the save skill. The first write creates `.memories/`
   and its `.gitignore` (holding `current_state.md` and
   `session_log.md`).

3. **Carry over the state memories.**
   - `current_state` → copy, then update it in the normal save.
   - `decisions` → copy, reordered oldest first (new entries get
     appended at the end from now on).
   - `gotchas` → copy.
   - `session_log` → copy.

4. **Fold in the extras, if they're still relevant.** SuperClaude-era
   `session_*`, `session_checkpoints/*`, `current_work_*`:
   - lasting choices → `decisions`, keeping their original dates
   - traps and workarounds → `gotchas`
   - dated session summaries → `session_log` entries, keeping the
     newest 10 (`n/a` for HEAD when none was recorded)
   - work still in flight → `current_state`, only if git history and
     this session don't show it finished
   - durable notes on one area (for example
     `living_world/weather_frontlayer`) → keep as their own
     `.memories/<name>.md`

5. **Don't copy the reference memories.** `project_overview`,
   `codebase_structure`, `code_style_conventions`, `suggested_commands`
   and `task_completion_checklist` cover what `CLAUDE.md` is for. Compare
   each one against the repo's `CLAUDE.md` (and `.claude/CLAUDE.md` if
   present). Collect only the facts that are missing there and still
   true. Those become the "Suggested `CLAUDE.md` updates" in the save
   report. Don't edit `CLAUDE.md` without a yes.

6. **Skip** anything stale, superseded, or already in `CLAUDE.md`, the
   README, or another memory. Drop references to Serena itself (its
   tools, onboarding, `.serena/` paths) or point them at `.memories/`.

7. **Leave `.serena/` untouched.** No edits, no deletes. The report says
   it can be removed once the user has checked the new files.

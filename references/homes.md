| Kind of fact | Home | Format |
|---|---|---|
| Overview, layout, commands, conventions | `CLAUDE.md`, under 200 lines | Prose and short lists |
| Guidance for one part of the tree | `.claude/rules/<name>.md` | Frontmatter `paths:` with globs. An existing nested `CLAUDE.md` in that directory is also fine: leave it |
| A repeatable multi-step procedure | `.claude/skills/<name>/SKILL.md` | `name` and `description` frontmatter, steps in the body, scripts beside it |
| Something that must happen every time | A hook in `.claude/settings.json` | Prose is a request, a hook is enforcement. Write it with the `update-config` skill |
| A command that may run without asking, or must never run | `permissions` in `.claude/settings.json`, or `.claude/settings.local.json` when it is the user's alone | An `allow`, `ask` or `deny` rule. Prose is a request, a rule is enforcement. Write it with the `update-config` skill. An `allow` rule widens what Claude does unasked, so the proposal says so |
| Decisions | `.memories/decisions.md` | `### YYYY-MM-DD: <decision>`, then `- **Why:**` and `- **Rejected:**` |
| Traps and their fixes | `.memories/gotchas.md` | `- **<Title>**: symptom, then fix` |
| In-flight work | `.memories/current_state.md` | `## In flight`, `## Next steps`, `## Blockers / open questions` |
| Facts about this machine that hold in every repo: the shell, the OS, how Claude Code behaves | `~/.claude/CLAUDE.md` | Outside the repo, so the proposal says the text leaves it. It loads in every session of every repo, so a move here is not a cut. Never a fact about this repo |
| Personal preferences | Native auto memory | Never in the repo |

---
name: setup
description: Set this repository up for context-kit. Audits where its context lives today, then moves each kind of fact to its one home (lean CLAUDE.md, path-scoped rules, skills, hooks, .memories/). Run once per repo; safe to rerun.
argument-hint: "[note, e.g. what to leave alone]"
disable-model-invocation: true
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/scripts/memory-context.sh" *)
---

# Setup

Give every kind of project fact one home, and keep what loads into every
session small. Show the full list of proposed changes before making any,
apply only the ones the user accepts, and never commit.

Note from the user: $ARGUMENTS

## Audit (already gathered)

```!
"${CLAUDE_PLUGIN_ROOT}/scripts/memory-context.sh" audit
```

## Homes

```!
"${CLAUDE_PLUGIN_ROOT}/scripts/memory-context.sh" homes
```

## Process

Skip any step the audit shows is done, and say so in one line. If every
step is done, report "Nothing to change" and stop.

1. **`CLAUDE.md: none`**: tell the user to run `/init`, then rerun
   `/context-kit:setup`. Stop.
2. **Sort `CLAUDE.md`.** First grep `.memories/dream/*.md` (if any)
   for `[applied]` proposals: each one's Target and Change is a fact
   the user already placed. Leave that text where it is, in whichever
   file it now sits, unless the note from the user asks to move it,
   and say in one line which facts you left and why. Then read
   `CLAUDE.md`. Name each section's home from the
   table. Propose a move for every section whose home is elsewhere. A
   file that is already lean gets no proposals. `CLAUDE.md READERS` is
   code that names the file: search each one for `CLAUDE.md` (skip
   generated files and tests that only use it as a fixture). A section
   that code parses stays where it is; list it with the file that reads
   it, so the user can decide instead of finding a broken script later.
   Then read each rule the audit marks `paths: no`: it loads in every
   session, like `CLAUDE.md`. Propose `paths:` globs if it covers one
   part of the tree, or a skill if it is a procedure. If it applies
   everywhere, leave it and say why in one line. A rule with `paths:`
   loads when Claude reads, writes or edits a matching file, not when
   a command only runs in that folder. Pick globs that match the files
   the work opens first, and name one in the proposal.
   `ALWAYS LOADED` is every file that loads into every session, with
   the total: `CLAUDE.md`, `CLAUDE.local.md`, each file they pull in
   with an `@path` import, and each rule without `paths:`. Hold that
   total to 200 lines, not `CLAUDE.md` alone. Sort an imported file's
   sections the same way. When the whole file is reference material,
   propose swapping the import for its path in backticks, so it is
   read when needed and not in every session. A file other tools read
   too (`AGENTS.md`) is theirs as well: list what you would move and
   let the user decide. `CLAUDE.local.md` is the user's own and git
   ignores it: project state in it goes to `.memories/`, a preference
   stays.
   `USER CLAUDE.md` is the user's own file. It loads in every session
   of every repo and is not in the total. When a proposal moves text
   into it, show its size before and after beside the total, and don't
   count those lines as cut: they still load here.
3. **Homes block.** If `MEMORY GITIGNORE: ignored`, skip this step and
   say why in one line: git ignores `.memories/` here, so the block
   would point everyone else at files they don't have. Otherwise, if
   `HOMES BLOCK: absent`, propose adding this to `CLAUDE.md`, replacing
   any existing "where things live" section:

   ```markdown
   ## Where context lives

   One home per fact. Pick the home before writing anything down.

   - Overview, layout, commands, conventions: this file, kept under 200 lines.
   - Guidance for one part of the tree: `.claude/rules/<name>.md` with `paths:`.
   - A repeatable procedure: `.claude/skills/<name>/SKILL.md`.
   - Must happen every time: a hook in `.claude/settings.json`.
   - Decisions and traps: `.memories/decisions.md`, `.memories/gotchas.md`. Grep there before assuming something is not recorded.
   - In-flight work: `.memories/current_state.md`, written by `/save`.
   - Personal preferences: native auto memory, never project state.
   ```

4. **`.memories/`.** If `MEMORY GITIGNORE` is `missing` or
   `incomplete`, propose `.memories/.gitignore` holding the two lines
   `current_state.md` and `session_log.md`. Those two change every
   session and are personal; decisions and gotchas are committed.
5. **Curated-tier guard (optional).** If `ASK RULES: absent`, offer to
   merge this into `.claude/settings.json`, so no session rewrites
   always-loaded instructions without the user seeing it:

   ```json
   {
     "permissions": {
       "ask": ["Edit(/CLAUDE.md)", "Edit(/.claude/rules/**)"]
     }
   }
   ```

   The leading `/` anchors at the repo root, so name the file the audit
   found: when it shows `CLAUDE.md: .claude/CLAUDE.md`, write
   `Edit(/.claude/CLAUDE.md)` instead.

6. **Show the proposals** as one numbered list: what moves, from where,
   to where, and the `ALWAYS LOADED` total before and after. When a
   move goes from a home git tracks to one under `IGNORED HOMES`, say
   so in that proposal: the text leaves the repo, and everyone else
   who works in it loses it. Then wait for the user's choice. If the note above already accepts or rejects
   proposals, apply that choice without asking again.
7. **Apply** the accepted ones. Moved text keeps its wording and takes
   the home's format. Write the new home first, then remove the text
   from `CLAUDE.md`, so no fact has two homes. If a write fails, leave
   that section in `CLAUDE.md` and say so: a fact with no home is
   worse than one with two. Apply the guard last: it starts prompting
   on `CLAUDE.md` edits as soon as it exists.

## Report

- What changed, one line per file, and the `ALWAYS LOADED` total before
  and after.
- What to run next: `/save` at stopping points and `/load` to restore;
  `/doctor prompt-audit` for stale or conflicting instructions;
  `/skill-doctor` for what each skill costs in context;
  `/fewer-permission-prompts` for repeated permission prompts; the
  `skill-creator` plugin to build and test a new skill.

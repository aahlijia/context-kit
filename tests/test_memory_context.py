"""Behavior of scripts/memory-context.sh under stock /bin/bash."""

import json
import os
import re
import subprocess
import time
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "memory-context.sh"

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}

STATE = """# Current State

_Last saved: 2026-12-01 (session abc)_

## In flight
- wiring the parser

## Next steps
1. ship it

## Blockers / open questions
- none yet
"""


# The line append adds under each new gotcha.
ADDED = f"  Added: {date.today().isoformat()}\n"


def git(repo: Path, *args: str) -> str:
    """Run git in repo with an isolated config and return stdout."""
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        env={**os.environ, **GIT_ENV},
        capture_output=True,
        text=True,
        check=True,
    )

    return result.stdout.strip()


def commit(repo: Path, name: str) -> str:
    """Commit one new file and return the short HEAD."""
    (repo / name).write_text(name)
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", f"add {name}")

    return git(repo, "rev-parse", "--short", "HEAD")


def script_env(repo: Path) -> dict[str, str]:
    """The environment the script runs in: repo as project, empty HOME."""
    env = {
        **os.environ,
        **GIT_ENV,
        "CLAUDE_PROJECT_DIR": str(repo),
        "HOME": str(repo.parent),
    }
    env.pop("CLAUDE_CONFIG_DIR", None)

    return env


def run(repo: Path, *args: str, stdin: str = "") -> str:
    """Run the script in repo with an empty HOME and return stdout."""
    result = subprocess.run(
        ["/bin/bash", str(SCRIPT), *args],
        cwd=repo,
        env=script_env(repo),
        input=stdin,
        capture_output=True,
        text=True,
        check=True,
    )

    return result.stdout


def run_utf8(repo: Path, *args: str) -> bytes:
    """Run the script under a UTF-8 locale and return raw stdout."""
    env = {**script_env(repo), "LANG": "en_US.UTF-8"}
    env.pop("LC_ALL", None)
    result = subprocess.run(
        ["/bin/bash", str(SCRIPT), *args],
        cwd=repo,
        env=env,
        capture_output=True,
        check=True,
    )

    return result.stdout


def write_memory(repo: Path, name: str, text: str) -> None:
    """Write one file into the repo's .memories folder."""
    folder = repo / ".memories"
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(text)


def saved_at(repo: Path, sha: str) -> None:
    """Record a save at sha as the top session_log entry."""
    write_memory(
        repo,
        "session_log.md",
        f"- 2026-12-01 | {sha} | session abc | summary\n",
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A git repo with one commit on main."""
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    commit(path, "a.txt")

    return path


def test_digest_is_silent_without_memory(repo: Path) -> None:
    assert run(repo, "digest") == ""


def test_digest_points_at_the_memory_folder(repo: Path) -> None:
    write_memory(repo, "current_state.md", STATE)

    first_line = run(repo, "digest").splitlines()[0]

    assert first_line.endswith("is in .memories/")


def test_digest_prints_the_three_state_sections(repo: Path) -> None:
    write_memory(repo, "current_state.md", STATE)

    out = run(repo, "digest")

    assert "In flight:\n- wiring the parser\n" in out
    assert "Next steps:\n1. ship it\n" in out
    assert "Blockers / open questions:\n- none yet\n" in out


def test_digest_caps_in_flight_at_six_lines(repo: Path) -> None:
    items = "".join(f"- item {n}\n" for n in range(1, 9))
    write_memory(repo, "current_state.md", f"## In flight\n{items}")

    out = run(repo, "digest")

    assert "- item 6\n" in out
    assert "- item 7" not in out


def test_digest_cuts_a_line_past_200_characters(repo: Path) -> None:
    write_memory(repo, "current_state.md", f"## Next steps\n1. {'x' * 300}\n")

    assert f"1. {'x' * 197}…\n" in run(repo, "digest")


def test_digest_keeps_a_line_of_200_characters(repo: Path) -> None:
    line = f"- {'x' * 198}"
    write_memory(repo, "current_state.md", f"## In flight\n{line}\n")

    assert f"{line}\n" in run(repo, "digest")


def test_digest_counts_characters_not_bytes(repo: Path) -> None:
    write_memory(repo, "current_state.md", f"## Blockers\n- {'é' * 300}\n")

    assert f"- {'é' * 198}…\n" in run(repo, "digest")


def write_bytes(path: Path, data: bytes) -> None:
    """Write raw bytes, for a file holding an invalid UTF-8 byte."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def test_digest_keeps_a_section_with_a_bad_byte(repo: Path) -> None:
    state = b"## In flight\n- bad \xff byte\n- after it\n"
    write_bytes(repo / ".memories" / "current_state.md", state)

    out = run_utf8(repo, "digest")

    assert b"In flight:\n- bad \xff byte\n- after it\n" in out


def test_digest_reads_a_save_whose_summary_has_a_bad_byte(repo: Path) -> None:
    log = b"- 2026-12-01 | abc1234 | session abc | bad \xff byte\n"
    write_bytes(repo / ".memories" / "session_log.md", log)

    assert b"Last /save: 2026-12-01 (" in run_utf8(repo, "digest")


def test_load_lists_gotcha_titles_past_a_bad_byte(repo: Path) -> None:
    gotchas = b"- **Bad \xff title**: fix\n- **Next**: fix\n"
    write_bytes(repo / ".memories" / "gotchas.md", gotchas)

    assert b"2: Next\n" in run_utf8(repo, "load")


def test_audit_reads_rule_frontmatter_with_a_bad_byte(repo: Path) -> None:
    rule = b'---\nname: \xff\npaths:\n  - "src/**"\n---\nUse v2.\n'
    write_bytes(repo / ".claude" / "rules" / "api.md", rule)

    assert b"  api.md (paths: yes)\n" in run_utf8(repo, "audit")


def test_freshness_up_to_date_when_saved_head_is_head(repo: Path) -> None:
    saved_at(repo, git(repo, "rev-parse", "--short", "HEAD"))

    assert "(up to date)" in run(repo, "digest")


def test_freshness_counts_commits_since_the_save(repo: Path) -> None:
    saved_at(repo, git(repo, "rev-parse", "--short", "HEAD"))
    commit(repo, "b.txt")
    commit(repo, "c.txt")

    assert "(2 commits since last save)" in run(repo, "digest")


def test_freshness_flags_a_saved_head_missing_from_history(
    repo: Path,
) -> None:
    saved_at(repo, "deadbee")

    assert "deadbee is not in history" in run(repo, "digest")


def test_freshness_flags_a_saved_head_on_another_branch(repo: Path) -> None:
    git(repo, "checkout", "-q", "-b", "side")
    side = commit(repo, "side.txt")
    git(repo, "checkout", "-q", "main")
    saved_at(repo, side)

    assert f"{side} is not an ancestor of HEAD" in run(repo, "digest")


def test_freshness_without_a_save_has_nothing_to_compare(repo: Path) -> None:
    write_memory(repo, "current_state.md", STATE)

    assert "never (no saved HEAD to compare)" in run(repo, "digest")


def test_load_is_the_default_mode(repo: Path) -> None:
    out = run(repo)

    assert out.startswith(f"REPO: {repo.resolve()}\n")
    assert "MEMORY: none" in out


def test_save_reports_a_first_save_without_memory(repo: Path) -> None:
    assert "STATUS: first save" in run(repo, "save")


def test_save_leaves_the_session_log_to_log_mode(repo: Path) -> None:
    write_memory(repo, "current_state.md", STATE)
    saved_at(repo, "abc1234")

    assert "session_log.md ===" not in run(repo, "save")


def headings(count: int) -> str:
    """A decisions file with count dated headings."""
    return "".join(
        f"### 2026-12-01: decision {n}\n- **Why:** x\n" for n in range(count)
    )


def test_save_asks_to_fold_past_forty_decisions(repo: Path) -> None:
    write_memory(repo, "decisions.md", headings(41))

    assert "FOLD: 41 decisions, past 40." in run(repo, "save")


def test_save_does_not_ask_to_fold_forty_decisions(repo: Path) -> None:
    write_memory(repo, "decisions.md", headings(40))

    assert "FOLD:" not in run(repo, "save")


def bullets(count: int) -> str:
    """A gotchas file with count bullets."""
    return "# Gotchas\n\n" + "".join(f"- trap {n}\n" for n in range(count))


def test_save_asks_to_fold_past_thirty_gotchas(repo: Path) -> None:
    write_memory(repo, "gotchas.md", bullets(31))

    assert "FOLD: 31 gotchas, past 30." in run(repo, "save")


def test_save_does_not_ask_to_fold_thirty_gotchas(repo: Path) -> None:
    write_memory(repo, "gotchas.md", bullets(30))

    assert "FOLD:" not in run(repo, "save")


# --- The short digest and the save nudge ------------------------------


def test_short_digest_is_one_line_after_a_recent_save(repo: Path) -> None:
    write_memory(repo, "current_state.md", STATE)
    saved_at(repo, git(repo, "rev-parse", "--short", "HEAD"))

    out = run(repo, "digest", "--short")

    assert out.splitlines() == [
        "[context-kit] Memory in .memories/. Last /save: 2026-12-01 "
        "(up to date). /load restores it."
    ]


def test_short_digest_is_silent_without_memory(repo: Path) -> None:
    assert run(repo, "digest", "--short") == ""


def commits(repo: Path, count: int) -> None:
    """Make count commits on HEAD."""
    for n in range(count):
        commit(repo, f"c{n}.txt")


def test_digest_asks_for_a_save_after_twenty_commits(repo: Path) -> None:
    write_memory(repo, "current_state.md", STATE)
    saved_at(repo, git(repo, "rev-parse", "--short", "HEAD"))
    commits(repo, 20)

    nudge = "20 commits since the last save: run /save"
    assert nudge in run(repo, "digest")
    assert nudge in run(repo, "digest", "--short")


def test_digest_does_not_ask_for_a_save_after_nineteen_commits(
    repo: Path,
) -> None:
    write_memory(repo, "current_state.md", STATE)
    saved_at(repo, git(repo, "rev-parse", "--short", "HEAD"))
    commits(repo, 19)

    assert "run /save" not in run(repo, "digest")


def test_hooks_send_the_short_digest_after_resume_and_compact() -> None:
    hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())
    commands = {
        entry["matcher"]: entry["hooks"][0]["command"]
        for entry in hooks["hooks"]["SessionStart"]
    }

    short = [m for m, c in commands.items() if "--short" in c]
    assert short == ["resume|compact"]
    assert any("clear" in m and "--short" not in commands[m] for m in commands)


# --- Memory that git holds but nobody committed -----------------------


def tracked_gotchas(repo: Path) -> None:
    """Commit .memories as a first save leaves it: git tracks gotchas."""
    write_memory(repo, ".gitignore", "current_state.md\nsession_log.md\n")
    write_memory(repo, "gotchas.md", bullets(2))
    write_memory(repo, "current_state.md", STATE)
    git(repo, "add", ".memories")
    git(repo, "commit", "-q", "-m", "memory")


UNCOMMITTED = (
    "UNCOMMITTED MEMORY: gotchas.md (git tracks it; /save never commits)"
)


def test_digest_load_and_save_flag_uncommitted_memory(repo: Path) -> None:
    tracked_gotchas(repo)
    write_memory(repo, "gotchas.md", bullets(3))

    for mode in ("digest", "load", "save"):
        assert UNCOMMITTED in run(repo, mode), mode
    assert UNCOMMITTED in run(repo, "digest", "--short")


def test_committed_memory_is_not_flagged(repo: Path) -> None:
    tracked_gotchas(repo)

    assert "UNCOMMITTED MEMORY" not in run(repo, "digest")


def test_ignored_memory_is_not_flagged(repo: Path) -> None:
    tracked_gotchas(repo)
    write_memory(repo, "current_state.md", STATE + "- more\n")

    assert "UNCOMMITTED MEMORY" not in run(repo, "digest")


def test_digest_flags_a_stash_that_holds_memory(repo: Path) -> None:
    tracked_gotchas(repo)
    write_memory(repo, "gotchas.md", bullets(3))
    git(repo, "stash", "push", "-q", "-m", "switching branches")

    out = run(repo, "digest")

    assert "STASHED MEMORY: stash@{0} holds .memories changes" in out
    assert "git diff 'stash@{0}^1' 'stash@{0}' -- .memories" in out


def test_digest_ignores_a_stash_without_memory(repo: Path) -> None:
    tracked_gotchas(repo)
    (repo / "a.txt").write_text("changed")
    git(repo, "stash", "push", "-q")

    assert "STASHED MEMORY" not in run(repo, "digest")


def session_log(repo: Path) -> list[str]:
    """The lines of the repo's session_log.md."""
    return (repo / ".memories" / "session_log.md").read_text().splitlines()


def test_log_puts_a_dated_entry_with_head_first(repo: Path) -> None:
    saved_at(repo, "abc1234")
    head = git(repo, "rev-parse", "--short", "HEAD")

    out = run(repo, "log", "s1", "did things")

    entry = f"- {date.today().isoformat()} | {head} | session s1 | did things"
    assert session_log(repo) == [
        entry,
        "- 2026-12-01 | abc1234 | session abc | summary",
    ]
    assert f"LOGGED: {entry}" in out


def test_log_keeps_the_newest_ten_entries(repo: Path) -> None:
    old = "".join(
        f"- 2026-11-{n:02} | abc | session x | {n}\n" for n in range(1, 13)
    )
    write_memory(repo, "session_log.md", old)

    run(repo, "log", "s1", "new")

    lines = session_log(repo)
    assert len(lines) == 10
    assert lines[0].endswith("| new")
    assert lines[-1].endswith("| 9")


def test_log_creates_the_memory_folder(repo: Path) -> None:
    run(repo, "log", "s1", "first")

    assert session_log(repo)[0].endswith("| session s1 | first")


def test_log_keeps_a_summary_on_one_line(repo: Path) -> None:
    run(repo, "log", "s1", "one\ntwo")

    assert session_log(repo)[0].endswith("| one two")


def test_log_without_a_summary_writes_nothing(repo: Path) -> None:
    out = run(repo, "log", "s1")

    assert out.startswith("log: usage")
    assert not (repo / ".memories").exists()


def memory(repo: Path, name: str) -> str:
    """The text of one file in the repo's .memories folder."""
    return (repo / ".memories" / name).read_text()


def test_write_replaces_a_memory_with_stdin(repo: Path) -> None:
    write_memory(repo, "current_state.md", "# old\n")

    out = run(repo, "write", "current_state", stdin=STATE)

    assert memory(repo, "current_state.md") == STATE
    assert "WROTE: " in out


def test_write_with_no_input_keeps_the_file(repo: Path) -> None:
    write_memory(repo, "current_state.md", STATE)

    out = run(repo, "write", "current_state")

    assert memory(repo, "current_state.md") == STATE
    assert out.startswith("write: no input")


def test_append_adds_stdin_to_the_end(repo: Path) -> None:
    write_memory(repo, "gotchas.md", "# Gotchas\n- **A**: x\n")

    out = run(repo, "append", "gotchas", stdin="- **B**: y\n")

    assert (
        memory(repo, "gotchas.md")
        == f"# Gotchas\n- **A**: x\n- **B**: y\n{ADDED}"
    )
    assert "APPENDED: " in out


def test_append_on_a_first_save_creates_the_memory_folder(
    repo: Path,
) -> None:
    run(repo, "append", "decisions", stdin="# Decisions\n")

    assert memory(repo, "decisions.md") == "# Decisions\n"


def test_a_first_save_ignores_current_state_and_session_log(
    repo: Path,
) -> None:
    run(repo, "write", "current_state", stdin=STATE)

    ignored = memory(repo, ".gitignore").splitlines()
    assert ignored == ["current_state.md", "session_log.md"]


def test_a_first_log_also_ignores_current_state_and_session_log(
    repo: Path,
) -> None:
    run(repo, "log", "s1", "first")

    assert "session_log.md" in memory(repo, ".gitignore")


def test_write_leaves_an_existing_memory_folder_unignored(repo: Path) -> None:
    write_memory(repo, "decisions.md", "# Decisions\n")

    run(repo, "write", "current_state", stdin=STATE)

    assert not (repo / ".memories" / ".gitignore").exists()


def test_write_reports_the_line_count_before_and_after(repo: Path) -> None:
    write_memory(repo, "decisions.md", "# Decisions\n- a\n- b\n")

    out = run(repo, "write", "decisions", stdin="# Decisions\n- a\n")

    assert "(3 -> 2 lines)" in out


def test_promote_moves_a_draft_over_the_memory(repo: Path) -> None:
    write_memory(repo, "decisions.md", "# Decisions\n- a\n")
    run(repo, "write", "decisions_draft", stdin="# Decisions\n")
    run(repo, "append", "decisions_draft", stdin="- a\n- b\n")

    out = run(repo, "promote", "decisions_draft", "decisions")

    assert memory(repo, "decisions.md") == "# Decisions\n- a\n- b\n"
    assert not (repo / ".memories" / "decisions_draft.md").exists()
    assert "PROMOTED: " in out
    assert "(2 -> 3 lines)" in out


def test_promote_without_a_draft_keeps_the_memory(repo: Path) -> None:
    write_memory(repo, "decisions.md", "# Decisions\n")

    out = run(repo, "promote", "decisions_draft", "decisions")

    assert memory(repo, "decisions.md") == "# Decisions\n"
    assert out.startswith("promote: no draft")


@pytest.mark.parametrize("names", [("x",), ("../x", "y"), ("x", "a/b")])
def test_promote_refuses_names_that_are_not_plain_words(
    repo: Path, names: tuple[str, ...]
) -> None:
    write_memory(repo, "x.md", "text\n")

    out = run(repo, "promote", *names)

    assert out.startswith("promote: usage")
    assert memory(repo, "x.md") == "text\n"


@pytest.mark.parametrize("name", ["../x", "a/b", "x.md", ""])
def test_write_refuses_a_name_that_is_not_a_plain_word(
    repo: Path, name: str
) -> None:
    out = run(repo, "write", name, stdin="text\n")

    assert out.startswith("write: usage")
    assert not (repo / "x.md").exists()
    assert not (repo / ".memories").exists()


def project_slug(repo: Path) -> str:
    """Claude Code's folder name for a project path."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(repo.resolve()))


def write_rule(repo: Path, name: str, text: str) -> None:
    """Write one file into the repo's .claude/rules folder."""
    path = repo / ".claude" / "rules" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_audit_starts_with_the_repo_header(repo: Path) -> None:
    assert run(repo, "audit").startswith(f"REPO: {repo.resolve()}\n")


def test_audit_reports_a_missing_claude_md(repo: Path) -> None:
    assert "CLAUDE.md: none\n" in run(repo, "audit")


def test_audit_counts_claude_md_lines(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("# App\n\none\ntwo\n")

    assert "CLAUDE.md: CLAUDE.md (4 lines)\n" in run(repo, "audit")


def test_audit_finds_claude_md_inside_dot_claude(repo: Path) -> None:
    (repo / ".claude").mkdir()
    (repo / ".claude" / "CLAUDE.md").write_text("# App\n")

    assert "CLAUDE.md: .claude/CLAUDE.md (1 lines)\n" in run(repo, "audit")


def test_audit_reports_the_homes_block_absent(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("# App\n")

    assert "HOMES BLOCK: absent\n" in run(repo, "audit")


def test_audit_reports_the_homes_block_present(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("# App\n\n## Where context lives\n")

    assert "HOMES BLOCK: present\n" in run(repo, "audit")


def test_audit_reports_no_claude_md_readers(repo: Path) -> None:
    assert "CLAUDE.md READERS: none\n" in run(repo, "audit")


def test_audit_lists_code_that_names_claude_md(repo: Path) -> None:
    guard = '{"ask": ["Edit(/CLAUDE.md)"]}\n'
    scripts = repo / "scripts"
    scripts.mkdir()
    (scripts / "gen.py").write_text('T = Path("CLAUDE.md").read_text()\n')
    (repo / "notes.md").write_text("See CLAUDE.md.\n")
    for folder in (repo / ".claude", repo / "examples" / "demo" / ".claude"):
        folder.mkdir(parents=True)
        (folder / "settings.json").write_text(guard)
    git(repo, "add", ".")

    out = run(repo, "audit")

    assert "CLAUDE.md READERS:\n  scripts/gen.py\n" in out
    assert "notes.md" not in out
    assert "settings.json" not in out


def test_audit_reports_no_ignored_homes(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("# App\n")

    assert "IGNORED HOMES: none\n" in run(repo, "audit")


def test_audit_lists_claude_folder_homes_git_ignores(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("# App\n")
    (repo / ".gitignore").write_text(".claude/\n")

    homes = ".claude/rules/ .claude/skills/ .claude/settings.json"
    assert f"IGNORED HOMES: {homes}\n" in run(repo, "audit")


def test_audit_lists_an_ignored_claude_md(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("# App\n")
    (repo / ".gitignore").write_text("CLAUDE.md\n")

    assert "IGNORED HOMES: CLAUDE.md\n" in run(repo, "audit")


def test_audit_reports_no_rules(repo: Path) -> None:
    assert "RULES: none\n" in run(repo, "audit")


def test_audit_marks_rules_with_paths_frontmatter(repo: Path) -> None:
    write_rule(repo, "api.md", '---\npaths:\n  - "src/api/**"\n---\nUse v2.\n')

    assert "  api.md (paths: yes)\n" in run(repo, "audit")


def test_audit_ignores_paths_outside_frontmatter(repo: Path) -> None:
    write_rule(repo, "style.md", "# Style\n\npaths: are not set here\n")

    assert "  style.md (paths: no)\n" in run(repo, "audit")


def test_audit_reports_a_missing_memory_gitignore(repo: Path) -> None:
    assert "MEMORY GITIGNORE: missing\n" in run(repo, "audit")


def test_audit_reports_an_incomplete_memory_gitignore(repo: Path) -> None:
    write_memory(repo, ".gitignore", "current_state.md\n")

    assert "MEMORY GITIGNORE: incomplete\n" in run(repo, "audit")


def test_audit_accepts_a_complete_memory_gitignore(repo: Path) -> None:
    write_memory(repo, ".gitignore", "current_state.md\nsession_log.md\n")

    assert "MEMORY GITIGNORE: ok\n" in run(repo, "audit")


def test_audit_reports_memory_ignored_by_the_repo(repo: Path) -> None:
    (repo / ".gitignore").write_text(".memories/\n")
    write_memory(repo, ".gitignore", "current_state.md\nsession_log.md\n")

    assert "MEMORY GITIGNORE: ignored\n" in run(repo, "audit")


def test_audit_reports_ask_rules_absent(repo: Path) -> None:
    assert "ASK RULES: absent\n" in run(repo, "audit")


def test_audit_detects_ask_rules_for_claude_md(repo: Path) -> None:
    (repo / ".claude").mkdir()
    (repo / ".claude" / "settings.json").write_text(
        '{"permissions": {"ask": ["Edit(/CLAUDE.md)"]}}\n'
    )

    assert "ASK RULES: present\n" in run(repo, "audit")


def test_audit_reports_no_native_memory(repo: Path) -> None:
    assert "NATIVE MEMORY: none\n" in run(repo, "audit")


def test_audit_counts_native_memory_files(repo: Path) -> None:
    home = repo.parent
    memory = home / ".claude" / "projects" / project_slug(repo) / "memory"
    memory.mkdir(parents=True)
    (memory / "MEMORY.md").write_text("- index\n")
    (memory / "feedback-tests.md").write_text("fact\n")

    assert "NATIVE MEMORY: 2 files\n" in run(repo, "audit")


def test_homes_prints_the_shared_homes_table(repo: Path) -> None:
    table = (ROOT / "references" / "homes.md").read_text()

    assert run(repo, "homes").strip() == table.strip()


def write_dream_output(repo: Path) -> None:
    """Create a /dream report and a work digest, as a past run leaves."""
    work = repo / ".memories" / "dream" / "work"
    work.mkdir(parents=True)
    (work.parent / "2026-12-04.md").write_text("# Dream report\n")
    (work / "abcd1234.md").write_text("SESSION: abcd1234\n")


def test_dream_output_is_not_listed_as_memory(repo: Path) -> None:
    write_memory(repo, "current_state.md", STATE)
    write_dream_output(repo)

    out = run(repo, "load")

    assert "current_state.md (" in out
    assert "2026-12-04.md" not in out
    assert "abcd1234.md" not in out


def test_dream_output_alone_is_not_project_memory(repo: Path) -> None:
    write_dream_output(repo)

    assert run(repo, "digest") == ""


def test_a_dream_steering_file_alone_is_not_project_memory(
    repo: Path,
) -> None:
    write_dream_output(repo)
    write_memory(repo, "dream-steering.md", "## Focus on\n\n## Ignore\n")

    assert run(repo, "digest") == ""


def write_transcripts(repo: Path, count: int, age_days: float) -> None:
    """Create empty session transcripts for the repo, backdated."""
    folder = repo.parent / ".claude" / "projects" / project_slug(repo)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.time() - age_days * 86400
    for n in range(count):
        path = folder / f"{age_days}-{n}.jsonl"
        path.write_text("{}\n")
        os.utime(path, (stamp, stamp))


def mark_dreamed(repo: Path, age_days: float) -> None:
    """Record a /dream run that finished some days ago."""
    marker = repo / ".memories" / "dream" / "last_run"
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("2026-11-01T00:00:00.000Z\n")
    stamp = time.time() - age_days * 86400
    os.utime(marker, (stamp, stamp))


def test_nudge_counts_sessions_since_the_last_dream(repo: Path) -> None:
    write_memory(repo, "current_state.md", STATE)
    write_transcripts(repo, 3, age_days=9)
    mark_dreamed(repo, age_days=5)
    write_transcripts(repo, 10, age_days=1)

    out = run(repo, "digest", "--nudge")

    assert "10 sessions here have not been through /dream" in out


def test_nudge_counts_every_session_before_the_first_dream(
    repo: Path,
) -> None:
    write_memory(repo, "current_state.md", STATE)
    write_transcripts(repo, 12, age_days=1)

    out = run(repo, "digest", "--nudge")

    assert "12 sessions here have not been through /dream" in out


def test_nudge_is_silent_below_ten_sessions(repo: Path) -> None:
    write_memory(repo, "current_state.md", STATE)
    write_transcripts(repo, 9, age_days=1)

    assert "/dream" not in run(repo, "digest", "--nudge")


def test_digest_without_the_flag_never_nudges(repo: Path) -> None:
    write_memory(repo, "current_state.md", STATE)
    write_transcripts(repo, 12, age_days=1)

    assert "/dream" not in run(repo, "digest")


def test_a_repo_under_a_folder_named_dream_keeps_its_memory(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "dream" / "app"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "a.txt")
    write_memory(repo, "current_state.md", STATE)

    assert "wiring the parser" in run(repo, "digest")
    assert "STATUS: first save" not in run(repo, "save")


def commit_memory(repo: Path, name: str, text: str) -> None:
    """Write one memory file and commit it, as decisions and gotchas are."""
    write_memory(repo, name, text)
    git(repo, "add", f".memories/{name}")
    git(repo, "commit", "-q", "-m", f"add {name}")


def add_worktree(repo: Path) -> Path:
    """Add a linked worktree of repo, on a branch of its own."""
    path = repo.parent / "wt"
    git(repo, "worktree", "add", "-q", "-b", "feature", str(path))

    return path


def test_digest_in_a_worktree_reads_the_main_checkouts_state(
    repo: Path,
) -> None:
    commit_memory(repo, "gotchas.md", "- **Trap**: fix\n")
    write_memory(repo, "current_state.md", STATE)
    tree = add_worktree(repo)

    assert "In flight:\n- wiring the parser\n" in run(tree, "digest")


def test_a_worktree_measures_freshness_from_the_main_checkouts_save(
    repo: Path,
) -> None:
    commit_memory(repo, "gotchas.md", "- **Trap**: fix\n")
    saved_at(repo, git(repo, "rev-parse", "--short", "HEAD"))
    tree = add_worktree(repo)

    assert "Last /save: 2026-12-01 (up to date)." in run(tree, "digest")


def test_a_worktree_with_no_committed_memory_uses_the_main_checkouts(
    repo: Path,
) -> None:
    write_memory(repo, "current_state.md", STATE)
    tree = add_worktree(repo)

    assert "In flight:\n- wiring the parser\n" in run(tree, "digest")


def test_digest_says_a_worktree_with_no_memory_uses_the_main_checkouts(
    repo: Path,
) -> None:
    write_memory(repo, "current_state.md", STATE)
    tree = add_worktree(repo)

    assert "none is checked out in this worktree" in run(tree, "digest")


def test_save_says_a_worktree_with_no_memory_writes_to_the_main_checkout(
    repo: Path,
) -> None:
    write_memory(repo, "decisions.md", "### 2026-12-01: one\n")
    tree = add_worktree(repo)

    out = run(tree, "save")

    assert f"MEMORY: {repo.resolve()}/.memories (main checkout: none is" in out
    assert "STATE:" not in out


def test_a_worktree_with_committed_memory_has_no_main_checkout_note(
    repo: Path,
) -> None:
    commit_memory(repo, "gotchas.md", "- **Trap**: fix\n")
    tree = add_worktree(repo)

    assert "none is checked out" not in run(tree, "save")


def test_load_in_a_worktree_shows_the_main_checkouts_state(
    repo: Path,
) -> None:
    commit_memory(repo, "gotchas.md", "- **Trap**: fix\n")
    write_memory(repo, "current_state.md", STATE)
    tree = add_worktree(repo)

    assert f"=== current_state.md ===\n{STATE}" in run(tree, "load")


def test_log_in_a_worktree_writes_the_main_checkouts_session_log(
    repo: Path,
) -> None:
    commit_memory(repo, "gotchas.md", "- **Trap**: fix\n")
    saved_at(repo, "abc1234")
    tree = add_worktree(repo)

    run(tree, "log", "s1", "from the branch")

    assert session_log(repo)[0].endswith("| from the branch")
    assert session_log(repo)[1].startswith("- 2026-12-01 | abc1234 |")
    assert not (tree / ".memories" / "session_log.md").exists()


def test_write_in_a_worktree_puts_current_state_in_the_main_checkout(
    repo: Path,
) -> None:
    commit_memory(repo, "gotchas.md", "- **Trap**: fix\n")
    tree = add_worktree(repo)

    run(tree, "write", "current_state", stdin=STATE)

    assert memory(repo, "current_state.md") == STATE
    assert not (tree / ".memories" / "current_state.md").exists()


def test_append_in_a_worktree_writes_its_own_checked_out_memory(
    repo: Path,
) -> None:
    commit_memory(repo, "gotchas.md", "- **Trap**: fix\n")
    tree = add_worktree(repo)

    run(tree, "append", "gotchas", stdin="- **New**: fix\n")

    assert (
        memory(tree, "gotchas.md")
        == f"- **Trap**: fix\n- **New**: fix\n{ADDED}"
    )
    assert memory(repo, "gotchas.md") == "- **Trap**: fix\n"


def test_append_in_a_worktree_with_no_memory_checked_out_writes_main(
    repo: Path,
) -> None:
    write_memory(repo, "gotchas.md", "- **Trap**: fix\n")
    tree = add_worktree(repo)

    run(tree, "append", "gotchas", stdin="- **New**: fix\n")

    assert (
        memory(repo, "gotchas.md")
        == f"- **Trap**: fix\n- **New**: fix\n{ADDED}"
    )
    assert not (tree / ".memories").exists()


def test_save_in_a_worktree_names_the_folder_state_is_kept_in(
    repo: Path,
) -> None:
    commit_memory(repo, "gotchas.md", "- **Trap**: fix\n")
    tree = add_worktree(repo)

    assert f"STATE: {repo.resolve()}/.memories " in run(tree, "save")


def test_a_first_save_in_a_worktree_names_the_main_checkout(
    repo: Path,
) -> None:
    tree = add_worktree(repo)

    out = run(tree, "save")

    assert "STATUS: first save" in out
    assert f"STATE: {repo.resolve()}/.memories " in out


def test_the_main_checkout_prints_no_state_line(repo: Path) -> None:
    write_memory(repo, "current_state.md", STATE)

    assert "STATE:" not in run(repo, "save")


def test_a_worktree_of_a_bare_repo_keeps_its_own_state(repo: Path) -> None:
    bare = repo.parent / "bare.git"
    tree = repo.parent / "wt"
    git(repo.parent, "clone", "-q", "--bare", str(repo), str(bare))
    git(bare, "worktree", "add", "-q", str(tree), "main")
    write_memory(tree, "current_state.md", STATE)

    out = run(tree, "save")

    assert "STATE:" not in out
    assert "- wiring the parser" in out


def test_audit_totals_the_lines_of_claude_md(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("# App\n\none\n")

    out = run(repo, "audit")

    assert "ALWAYS LOADED: 3 lines\n  CLAUDE.md (3 lines)\n" in out


def test_audit_reports_nothing_always_loaded_without_instructions(
    repo: Path,
) -> None:
    assert "ALWAYS LOADED: 0 lines\n" in run(repo, "audit")


def test_audit_counts_a_file_claude_md_imports(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("# App\nSee @docs/notes.md for more.\n")
    (repo / "docs").mkdir()
    (repo / "docs" / "notes.md").write_text("a\nb\nc\n")

    out = run(repo, "audit")

    assert "ALWAYS LOADED: 5 lines\n" in out
    assert "  docs/notes.md (3 lines)\n" in out


def test_audit_resolves_an_import_from_the_file_that_holds_it(
    repo: Path,
) -> None:
    (repo / "CLAUDE.md").write_text("@docs/a.md\n")
    (repo / "docs").mkdir()
    (repo / "docs" / "a.md").write_text("x\n@b.md\n")
    (repo / "docs" / "b.md").write_text("1\n2\n3\n4\n")

    out = run(repo, "audit")

    assert "ALWAYS LOADED: 7 lines\n" in out
    assert "  docs/b.md (4 lines)\n" in out


def test_audit_follows_imports_four_hops_and_no_further(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("@h1.md\n")
    for n in range(1, 6):
        (repo / f"h{n}.md").write_text(f"@h{n + 1}.md\n")

    out = run(repo, "audit")

    assert "ALWAYS LOADED: 5 lines\n" in out
    assert "h5.md" not in out


def test_audit_stops_at_an_import_cycle(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("@a.md\n")
    (repo / "a.md").write_text("@CLAUDE.md\nx\n")

    assert "ALWAYS LOADED: 3 lines\n" in run(repo, "audit")


def test_audit_counts_a_file_imported_twice_once(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("@notes.md\n")
    (repo / "CLAUDE.local.md").write_text("@notes.md\n")
    (repo / "notes.md").write_text("a\nb\nc\n")

    assert "ALWAYS LOADED: 5 lines\n" in run(repo, "audit")


def test_audit_skips_an_import_in_backticks_or_a_code_fence(
    repo: Path,
) -> None:
    (repo / "CLAUDE.md").write_text("`@notes.md`\n```\n@notes.md\n```\n")
    (repo / "notes.md").write_text("a\nb\nc\n")

    assert "ALWAYS LOADED: 4 lines\n" in run(repo, "audit")


def test_audit_skips_an_at_name_that_is_not_a_file(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("Use @anthropic-ai/sdk here.\n")

    assert "ALWAYS LOADED: 1 lines\n" in run(repo, "audit")


def test_audit_counts_an_import_from_the_home_folder(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("@~/mine.md\n")
    (repo.parent / "mine.md").write_text("a\nb\n")

    assert "ALWAYS LOADED: 3 lines\n" in run(repo, "audit")


def test_audit_counts_claude_local_md(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("# App\n")
    (repo / "CLAUDE.local.md").write_text("mine\nalso mine\n")

    out = run(repo, "audit")

    assert "ALWAYS LOADED: 3 lines\n" in out
    assert "  CLAUDE.local.md (2 lines)\n" in out


def test_audit_counts_a_rule_without_paths(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("# App\n")
    write_rule(repo, "plain.md", "be kind\nalways\n")

    out = run(repo, "audit")

    assert "ALWAYS LOADED: 3 lines\n" in out
    assert "  .claude/rules/plain.md (2 lines)\n" in out


def test_audit_leaves_a_rule_with_paths_out_of_the_total(repo: Path) -> None:
    (repo / "CLAUDE.md").write_text("# App\n")
    write_rule(repo, "scoped.md", "---\npaths: ['src/**']\n---\nx\n")

    assert "ALWAYS LOADED: 1 lines\n" in run(repo, "audit")


def test_audit_counts_an_import_on_a_line_that_is_not_utf8(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
    (repo / "CLAUDE.md").write_bytes(b"caf\xe9 @notes.md\n")
    (repo / "notes.md").write_text("a\nb\n")

    assert "ALWAYS LOADED: 3 lines\n" in run(repo, "audit")


def test_audit_shows_the_size_of_the_users_own_claude_md(repo: Path) -> None:
    user = repo.parent / ".claude" / "CLAUDE.md"
    user.parent.mkdir(parents=True, exist_ok=True)
    user.write_text("a\nb\nc\n")

    out = run(repo, "audit")

    assert "USER CLAUDE.md: ~/.claude/CLAUDE.md (3 lines)\n" in out


def test_audit_says_when_the_user_has_no_claude_md(repo: Path) -> None:
    assert "USER CLAUDE.md: none\n" in run(repo, "audit")


# --- The purpose line ---------------------------------------------------


def test_load_takes_the_purpose_from_a_nested_claude_md(repo: Path) -> None:
    write_memory(repo, "gotchas.md", "# Gotchas\n")
    (repo / ".claude").mkdir(exist_ok=True)
    (repo / ".claude" / "CLAUDE.md").write_text("# Kit\n\nA memory plugin.\n")
    (repo / "README.md").write_text("Something else.\n")

    assert "PURPOSE: A memory plugin.\n" in run(repo, "load")


def test_load_skips_html_when_it_looks_for_the_purpose(repo: Path) -> None:
    write_memory(repo, "gotchas.md", "# Gotchas\n")
    (repo / "README.md").write_text(
        '<h1 align="center">\n  <img alt="kit" src="logo.svg">\n</h1>\n\n'
        "A memory plugin.\n"
    )

    assert "PURPOSE: A memory plugin.\n" in run(repo, "load")


# --- Gotchas for subagents, and recall on failure ----------------------

TRAPS = (
    "# Gotchas\n\n"
    "- **Disk fills from scratch output.** Clean `/tmp/build` first.\n"
    "  Match: `No space left on device`\n"
    '- **Windows CI encoding.** Pass `encoding="utf-8"` to write_text.\n'
)


def hook_json(out: str, event: str) -> str:
    """The additionalContext of a hook's JSON reply."""
    reply = json.loads(out)["hookSpecificOutput"]
    assert reply["hookEventName"] == event

    return reply["additionalContext"]


def test_subagent_mode_hands_every_gotcha_title_to_a_subagent(
    repo: Path,
) -> None:
    write_memory(repo, "gotchas.md", TRAPS)

    context = hook_json(run(repo, "subagent"), "SubagentStart")

    assert "Disk fills from scratch output" in context
    assert "Windows CI encoding" in context
    assert len(context) < 3200


def test_subagent_mode_shows_a_whole_file_at_the_fold_limit(
    repo: Path,
) -> None:
    # /save folds past 30 gotchas, and long titles run to about 90 bytes.
    title = "Trap {n:02d} " + "x" * 82
    many = "".join(f"- **{title.format(n=n)}** Fix.\n" for n in range(30))
    write_memory(repo, "gotchas.md", "# Gotchas\n\n" + many)

    context = hook_json(run(repo, "subagent"), "SubagentStart")

    assert "Trap 29 " in context
    assert "more in" not in context


def test_subagent_mode_points_at_the_file_when_titles_overflow(
    repo: Path,
) -> None:
    # A long gotchas file: not every title fits the subagent's budget.
    many = "".join(
        f"- **Trap number {n} about a long-named lane script.** Fix.\n"
        for n in range(120)
    )
    write_memory(repo, "gotchas.md", "# Gotchas\n\n" + many)

    context = hook_json(run(repo, "subagent"), "SubagentStart")

    assert len(context) < 3200
    assert "Trap number 0 " in context
    assert "more in .memories/gotchas.md" in context


def test_subagent_mode_escapes_titles_into_valid_json(repo: Path) -> None:
    traps = (
        "# Gotchas\n\n"
        '- **Quote "$@" in run.sh.** Or args split.\n'
        "- **A C:\\temp path\tbreaks.** Use forward slashes.\n"
        "- Untitled trap about caf\u00e9 encoding\n"
    )
    write_memory(repo, "gotchas.md", traps)

    context = hook_json(run(repo, "subagent"), "SubagentStart")

    assert 'Quote "$@" in run.sh.' in context
    assert "A C:\\temp path breaks." in context
    assert "caf\u00e9" in context


def test_subagent_mode_is_silent_without_memory(repo: Path) -> None:
    assert run(repo, "subagent") == ""


def test_hooks_register_the_subagent_digest() -> None:
    hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())

    commands = [
        h["command"]
        for e in hooks["hooks"]["SubagentStart"]
        for h in e["hooks"]
    ]
    assert any(c.endswith('memory-context.sh" subagent') for c in commands)


def failure_event(error: str) -> str:
    return json.dumps(
        {
            "hook_event_name": "PostToolUseFailure",
            "tool_name": "Bash",
            "tool_input": {"command": "make build"},
            "error": error,
        }
    )


def test_recall_shows_the_gotcha_whose_match_text_failed(repo: Path) -> None:
    write_memory(repo, "gotchas.md", TRAPS)
    event = failure_event("OSError: [Errno 28] No space left on device")

    context = hook_json(run(repo, "recall", stdin=event), "PostToolUseFailure")

    assert "Disk fills from scratch output" in context
    assert "Windows CI encoding" not in context


def test_recall_is_silent_when_no_match_text_fails(repo: Path) -> None:
    write_memory(repo, "gotchas.md", TRAPS)

    assert run(repo, "recall", stdin=failure_event("exit 1")) == ""


def test_recall_brings_back_the_whole_gotcha(repo: Path) -> None:
    write_memory(repo, "gotchas.md", TRAPS)
    event = failure_event("No space left on device")

    context = hook_json(run(repo, "recall", stdin=event), "PostToolUseFailure")

    assert "Clean `/tmp/build` first." in context


def test_recall_reads_archived_gotchas(repo: Path) -> None:
    write_memory(repo, "gotchas.md", "# Gotchas\n\n- **Other.** Fix.\n")
    write_memory(
        repo,
        "gotchas-archive.md",
        "# Old gotchas\n\n- **No numpy here.** Use the venv.\n"
        "  Match: `No module named 'numpy'`\n",
    )
    event = failure_event("ModuleNotFoundError: No module named 'numpy'")

    context = hook_json(run(repo, "recall", stdin=event), "PostToolUseFailure")

    assert "No numpy here" in context


def test_recall_takes_any_text_on_the_match_line(repo: Path) -> None:
    write_memory(
        repo,
        "gotchas.md",
        "# Gotchas\n\n- **Quote globs in zsh.** Quote `*`.\n"
        "  Match: `no matches found` or `quote the glob`\n",
    )
    event = failure_event("zsh: quote the glob in grep --include")

    context = hook_json(run(repo, "recall", stdin=event), "PostToolUseFailure")

    assert "Quote globs in zsh" in context


def test_recall_matches_quotes_and_backslashes_in_the_error(
    repo: Path,
) -> None:
    write_memory(
        repo,
        "gotchas.md",
        "# Gotchas\n\n- **Windows paths.** Use forward slashes.\n"
        '  Match: `cannot open "C:\\tmp"`\n',
    )
    event = failure_event('error: cannot open "C:\\tmp" for writing')

    context = hook_json(run(repo, "recall", stdin=event), "PostToolUseFailure")

    assert "Windows paths" in context


def test_recall_ignores_match_text_outside_the_error(repo: Path) -> None:
    write_memory(repo, "gotchas.md", TRAPS)
    event = json.dumps(
        {
            "hook_event_name": "PostToolUseFailure",
            "tool_input": {
                "command": 'echo \'"error": "No space left on device"\''
            },
            "error": "exit 1",
        }
    )

    assert run(repo, "recall", stdin=event) == ""


def test_recall_ignores_text_a_command_printed_before_failing(
    repo: Path,
) -> None:
    """All of recall's first 4 hits in real use matched printed files."""
    write_memory(repo, "gotchas.md", TRAPS)
    script = 'die "No space left on device"\n' + "echo building\n" * 100

    event = failure_event(f"Exit code 1\n{script}ls: x: No such file")

    assert run(repo, "recall", stdin=event) == ""


def test_recall_finds_an_error_at_the_end_of_long_output(repo: Path) -> None:
    write_memory(repo, "gotchas.md", TRAPS)
    log = "echo building\n" * 500 + "No space left on device\n" + "x" * 700

    context = hook_json(
        run(repo, "recall", stdin=failure_event(log)), "PostToolUseFailure"
    )

    assert "Disk fills from scratch output" in context


@pytest.mark.parametrize(
    "printed",
    [
        ".memories/gotchas.md:4:  Match: `No space left on device`",
        "  Match: `No space left on device`",
        ".memories/gotchas-archive.md:9:- No space left on device, twice",
    ],
)
def test_recall_ignores_a_gotcha_being_printed(
    repo: Path, printed: str
) -> None:
    write_memory(repo, "gotchas.md", TRAPS)

    event = failure_event(f"Exit code 1\n{printed}")

    assert run(repo, "recall", stdin=event) == ""


def test_recall_works_in_a_path_with_spaces(tmp_path: Path) -> None:
    spaced = tmp_path / "my project"
    spaced.mkdir()
    (spaced / ".memories").mkdir()
    (spaced / ".memories" / "gotchas.md").write_text(TRAPS)
    event = failure_event("No space left on device")

    context = hook_json(
        run(spaced, "recall", stdin=event), "PostToolUseFailure"
    )

    assert "Disk fills from scratch output" in context


def test_recall_is_silent_without_memory(repo: Path) -> None:
    event = failure_event("No space left on device")

    assert run(repo, "recall", stdin=event) == ""


def test_hooks_register_recall_on_failed_tool_calls() -> None:
    hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())

    commands = [
        h["command"]
        for e in hooks["hooks"]["PostToolUseFailure"]
        for h in e["hooks"]
    ]
    assert any(c.endswith('memory-context.sh" recall') for c in commands)


# --- Recall hits: evidence for which traps still bite -------------------


def hit_log(repo: Path) -> Path:
    """Where recall records the gotchas it showed: git's own folder."""
    return repo / ".git" / "context-kit" / "recall_hits"


def days_ago(n: int) -> str:
    return date.fromordinal(date.today().toordinal() - n).isoformat()


def test_recall_records_each_gotcha_it_shows(repo: Path) -> None:
    write_memory(repo, "gotchas.md", TRAPS)

    run(repo, "recall", stdin=failure_event("No space left on device"))

    today = date.today().isoformat()
    lines = hit_log(repo).read_text().splitlines()
    assert f"{today}\tDisk fills from scratch output." in lines
    assert not any("Windows CI encoding" in line for line in lines)


def test_recall_records_nothing_when_no_match_text_fails(repo: Path) -> None:
    write_memory(repo, "gotchas.md", TRAPS)

    run(repo, "recall", stdin=failure_event("exit 1"))

    assert not hit_log(repo).exists() or "\t" not in hit_log(repo).read_text()


def test_digest_starts_the_recall_log(repo: Path) -> None:
    write_memory(repo, "gotchas.md", TRAPS)

    run(repo, "digest")

    first = hit_log(repo).read_text().splitlines()[0]
    assert first == f"# since {date.today().isoformat()}"


def test_digest_keeps_the_recall_log_start(repo: Path) -> None:
    write_memory(repo, "gotchas.md", TRAPS)
    hit_log(repo).parent.mkdir()
    hit_log(repo).write_text(f"# since {days_ago(40)}\n")

    run(repo, "digest")

    assert hit_log(repo).read_text() == f"# since {days_ago(40)}\n"


def test_append_dates_each_new_gotcha(repo: Path) -> None:
    write_memory(repo, "gotchas.md", "# Gotchas\n- **A**: x\n")
    new = "- **B**: y\n  Match: `boom`\n- **C**: z\n"

    run(repo, "append", "gotchas", stdin=new)

    added = f"  Added: {date.today().isoformat()}"
    assert memory(repo, "gotchas.md") == (
        f"# Gotchas\n- **A**: x\n- **B**: y\n  Match: `boom`\n{added}\n"
        f"- **C**: z\n{added}\n"
    )


def test_append_keeps_a_date_the_gotcha_already_has(repo: Path) -> None:
    write_memory(repo, "gotchas.md", "# Gotchas\n")

    run(repo, "append", "gotchas", stdin="- **B**: y\n  Added: 2026-01-02\n")

    assert memory(repo, "gotchas.md").count("Added:") == 1


def test_append_dates_only_gotchas(repo: Path) -> None:
    run(repo, "append", "decisions", stdin="### 2026-12-01: x\n- **Why:** y\n")

    assert "Added:" not in memory(repo, "decisions.md")


def fold_fixture(repo: Path, extra: str, since: int = 60) -> None:
    """31 gotchas (past the fold cap) with extra first, and a recall log."""
    write_memory(repo, "gotchas.md", "# Gotchas\n" + extra + bullets(30)[11:])
    hit_log(repo).parent.mkdir(exist_ok=True)
    hit_log(repo).write_text(f"# since {days_ago(since)}\n")


def test_fold_lists_the_traps_still_biting(repo: Path) -> None:
    fold_fixture(repo, TRAPS[11:])
    with hit_log(repo).open("a") as log:
        log.write(f"{days_ago(9)}\tDisk fills from scratch output.\n")
        log.write(f"{days_ago(3)}\tDisk fills from scratch output.\n")

    out = run(repo, "save")

    assert "STILL BITING" in out
    biting = (
        f"  - Disk fills from scratch output. (2 times, last {days_ago(3)})"
    )
    assert biting in out.splitlines()


def test_fold_lists_quiet_traps_with_a_match_line(repo: Path) -> None:
    traps = (
        "- **Old trap.** Fix.\n  Match: `old error`\n"
        f"  Added: {days_ago(50)}\n"
        "- **New trap.** Fix.\n  Match: `new error`\n"
        f"  Added: {days_ago(5)}\n"
        "- **No match line.** Fix.\n"
    )
    fold_fixture(repo, traps)

    out = run(repo, "save").splitlines()

    quiet = out.index(next(line for line in out if line.startswith("QUIET")))
    listed = [line for line in out[quiet + 1 :] if line.startswith("  - ")]
    assert listed == ["  - Old trap."]


def test_fold_dates_an_undated_trap_from_the_log_start(repo: Path) -> None:
    fold_fixture(repo, "- **Undated.** Fix.\n  Match: `e`\n", since=5)

    assert "  - Undated." not in run(repo, "save").splitlines()


def test_fold_counts_only_recent_hits_as_biting(repo: Path) -> None:
    fold_fixture(repo, "- **Once.** Fix.\n  Match: `e`\n")
    with hit_log(repo).open("a") as log:
        log.write(f"{days_ago(45)}\tOnce.\n")

    out = run(repo, "save")

    assert "STILL BITING" not in out
    assert "  - Once." in out.splitlines()


def test_fold_without_a_recall_log_says_so(repo: Path) -> None:
    write_memory(repo, "gotchas.md", bullets(31))

    assert "No recall log yet" in run(repo, "save")


def test_no_fold_no_evidence(repo: Path) -> None:
    write_memory(repo, "gotchas.md", TRAPS)

    out = run(repo, "save")

    assert "STILL BITING" not in out
    assert "QUIET" not in out


def test_recall_still_shows_the_gotcha_when_the_log_is_read_only(
    repo: Path,
) -> None:
    write_memory(repo, "gotchas.md", TRAPS)
    hit_log(repo).parent.mkdir()
    hit_log(repo).write_text(f"# since {days_ago(40)}\n")
    hit_log(repo).chmod(0o444)
    event = failure_event("No space left on device")

    context = hook_json(run(repo, "recall", stdin=event), "PostToolUseFailure")

    assert "Disk fills from scratch output" in context


def test_fold_names_archived_traps_that_fired_again(repo: Path) -> None:
    fold_fixture(repo, "- **Extra.** Fix.\n")
    write_memory(
        repo,
        "gotchas-archive.md",
        "# Old gotchas\n\n- **No numpy here.** Use the venv.\n"
        "  Match: `No module named 'numpy'`\n",
    )
    with hit_log(repo).open("a") as log:
        log.write(f"{days_ago(2)}\tNo numpy here.\n")

    out = run(repo, "save")

    assert "ARCHIVED BUT BITING" in out
    assert "  - No numpy here. (1 time, last " + days_ago(2) + ")" in out


def test_browse_without_memory_says_so(repo: Path) -> None:
    assert run(repo, "browse", "--no-open").startswith("MEMORY: none")


def test_browse_builds_the_page_outside_the_repo(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    write_memory(repo, "gotchas.md", "# Gotchas\n\n- **A trap** and its fix\n")
    out = run(repo, "browse", "--no-open")
    page = Path(re.search(r"^PAGE: (.+)$", out, re.M).group(1))
    assert "A trap" in page.read_text()
    assert repo not in page.parents
    assert "OPENED" not in out

"""Behavior of scripts/dream_digest.py on synthetic transcripts."""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import dream_digest


class Transcript:
    """One session's records, with unique ids and rising timestamps."""

    def __init__(self, sid: str, start: str = "2026-11-20T10:00:00") -> None:
        self.sid = sid
        self.records: list[dict] = []
        clock = datetime.fromisoformat(start)
        self._clock = clock.replace(tzinfo=timezone.utc)

    def add(self, kind: str, **fields: object) -> dict:
        """Append one record of the given type."""
        self._clock += timedelta(minutes=1)
        record = {
            "type": kind,
            "uuid": f"{self.sid}-{len(self.records)}",
            "timestamp": self._clock.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "sessionId": self.sid,
            "cwd": "/repo",
            "gitBranch": "main",
            "entrypoint": "cli",
            **fields,
        }
        self.records.append(record)

        return record

    def prompt(self, text: str, **extra: object) -> None:
        """A prompt typed by the user."""
        message = {"role": "user", "content": text}
        self.add("user", message=message, **extra)

    def call(self, tool: str, **tool_input: object) -> str:
        """A tool call by the assistant. Returns its id."""
        call_id = f"toolu_{self.sid}_{len(self.records)}"
        block = {
            "type": "tool_use",
            "id": call_id,
            "name": tool,
            "input": tool_input,
        }
        message = {"role": "assistant", "content": [block]}
        self.add("assistant", message=message)

        return call_id

    def result(
        self,
        call_id: str,
        text: str = "done",
        error: bool = False,
        **extra: object,
    ) -> None:
        """The result of an earlier tool call."""
        block = {
            "type": "tool_result",
            "tool_use_id": call_id,
            "content": text,
            "is_error": error,
        }
        outcome: object = f"Error: {text}" if error else {"stdout": text}
        message = {"role": "user", "content": [block]}
        self.add("user", message=message, toolUseResult=outcome, **extra)

    def run(
        self,
        command: str,
        text: str = "done",
        error: bool = False,
        **extra: object,
    ) -> None:
        """A Bash call together with its result."""
        self.result(self.call("Bash", command=command), text, error, **extra)

    def interrupt(self) -> None:
        """The user pressing escape."""
        block = {"type": "text", "text": "[Request interrupted by user]"}
        self.add("user", message={"role": "user", "content": [block]})

    def write(self, folder: Path, age_days: float = 0) -> Path:
        """Write the records as <sid>.jsonl, optionally backdated."""
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{self.sid}.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in self.records))
        stamp = time.time() - age_days * 86400
        os.utime(path, (stamp, stamp))

        return path


@dataclass
class Env:
    """Where one test's repo, transcripts and digests live."""

    repo: Path
    sessions: Path
    out: Path
    capsys: pytest.CaptureFixture[str]

    def collect(self, *extra: str) -> str:
        """Run collect on the test transcripts and return the index."""
        args = ["collect", "--repo", str(self.repo)]
        args += ["--transcripts-dir", str(self.sessions), *extra]
        assert dream_digest.main(args) == 0

        return self.capsys.readouterr().out

    def digest(self, sid: str) -> str:
        """The digest written for one session."""
        return (self.out / f"{sid[:8]}.md").read_text()


@pytest.fixture
def env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Env:
    """A repo with no transcripts, isolated from the real ~/.claude."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "config"))
    repo = tmp_path / "repo"
    repo.mkdir()
    out = repo / ".memories" / "dream" / "work"

    return Env(repo, tmp_path / "sessions", out, capsys)


def one_session(sid: str = "aaaaaaaa-0001") -> Transcript:
    """A transcript that starts with one prompt, not yet written."""
    session = Transcript(sid)
    session.prompt("fix the parser")

    return session


# --- What each kind of record becomes ---------------------------------


def test_failed_call_is_listed_with_its_command_and_error(env: Env) -> None:
    session = one_session()
    session.run("npm test", "Cannot find module 'x'\nat load", error=True)
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "- FAIL Bash: npm test\n" in digest
    assert "    Cannot find module 'x'\n    at load\n" in digest


def test_a_long_error_keeps_its_first_and_last_lines(env: Env) -> None:
    session = one_session()
    error = "Exit code 1\ncollecting tests\nAssertionError: boom"
    session.run("pytest", error, error=True)
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "    Exit code 1\n    AssertionError: boom\n" in digest
    assert "collecting tests" not in digest


def test_failure_shows_the_next_call_of_that_tool_working(env: Env) -> None:
    session = one_session()
    session.run("npm test", "boom", error=True)
    session.result(session.call("Read", file_path="package.json"))
    session.run("npm ci")
    session.write(env.sessions)

    env.collect()

    assert "    then: Bash `npm ci` ok\n" in env.digest(session.sid)


def test_failure_shows_when_the_retry_failed_too(env: Env) -> None:
    session = one_session()
    session.run("npm test", "boom", error=True)
    session.run("npm test --force", "boom again", error=True)
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "    then: Bash `npm test --force` failed\n" in digest


def test_permission_denial_is_listed_as_denied_not_failed(env: Env) -> None:
    session = one_session()
    session.run(
        "git push --force",
        "blocked",
        error=True,
        toolDenialKind="permission-rule",
    )
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "- DENIED Bash: git push --force (permission-rule)\n" in digest
    assert "FAIL Bash: git push" not in digest


def test_user_rejection_is_listed_as_rejected(env: Env) -> None:
    session = one_session()
    call = session.call("Edit", file_path="/repo/src/a.py")
    session.result(call, "no", error=True, toolDenialKind="user-rejected")
    session.write(env.sessions)

    env.collect()

    assert "- REJECTED Edit: /repo/src/a.py\n" in env.digest(session.sid)


def test_interrupt_is_listed_with_the_call_it_cut_off(env: Env) -> None:
    session = one_session()
    session.call("Bash", command="sleep 100")
    session.interrupt()
    session.write(env.sessions)

    env.collect()

    assert "- INTERRUPT during Bash: sleep 100\n" in env.digest(session.sid)


def test_human_prompts_are_listed_in_order(env: Env) -> None:
    session = one_session()
    session.prompt("now add a test")
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "1. fix the parser\n2. now add a test\n" in digest


@pytest.mark.parametrize(
    "text, extra",
    [
        ("<task-notification>agent done</task-notification>", {}),
        ("<system-reminder>be careful</system-reminder>", {}),
        ("<local-command-stdout>ok</local-command-stdout>", {}),
        ("expanded skill body", {"isMeta": True}),
        ("summary of earlier work", {"isCompactSummary": True}),
        ("scheduled wakeup", {"promptSource": "system"}),
        ("handed back", {"origin": {"kind": "task"}}),
    ],
)
def test_machine_written_user_records_are_not_prompts(
    env: Env, text: str, extra: dict
) -> None:
    session = one_session()
    session.prompt(text, **extra)
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "COUNTS: prompts 1," in digest
    assert text not in digest


def test_prompt_typed_mid_turn_is_flagged_queued(env: Env) -> None:
    session = one_session()
    session.prompt("also update the changelog", promptSource="queued")
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "2. [queued] also update the changelog\n" in digest


def test_prompt_after_an_interrupt_is_flagged(env: Env) -> None:
    session = one_session()
    session.call("Bash", command="rm -rf build")
    session.interrupt()
    session.prompt("no, keep the build folder")
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "2. [after-interrupt] no, keep the build folder\n" in digest


def test_prompt_after_a_rejection_is_flagged(env: Env) -> None:
    session = one_session()
    call = session.call("Edit", file_path="/repo/a.py")
    session.result(call, "no", error=True, toolDenialKind="user-rejected")
    session.prompt("edit b.py instead")
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "2. [after-rejection] edit b.py instead\n" in digest


def test_an_accepted_suggestion_is_flagged(env: Env) -> None:
    session = one_session()
    session.prompt("yes, do that", promptSource="suggestion_accepted")
    session.write(env.sessions)

    env.collect()

    assert "2. [suggested] yes, do that\n" in env.digest(session.sid)


def test_slash_command_arguments_are_listed_as_a_prompt(env: Env) -> None:
    session = one_session()
    session.prompt(
        "<command-message>save</command-message>"
        "<command-name>/save</command-name>"
        "<command-args>before lunch</command-args>"
    )
    session.write(env.sessions)

    env.collect()

    assert "2. /save before lunch\n" in env.digest(session.sid)


def test_pasted_text_is_left_out_of_a_prompt(env: Env) -> None:
    session = one_session()
    session.prompt(
        '<pasted_content id="1">a very long log</pasted_content id="1">'
        " summarise this"
    )
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "2. [pasted text] summarise this\n" in digest
    assert "a very long log" not in digest


def test_interrupt_between_calls_names_the_last_one(env: Env) -> None:
    session = one_session()
    session.run("ls")
    session.interrupt()
    session.write(env.sessions)

    env.collect()

    assert "- INTERRUPT after Bash: ls\n" in env.digest(session.sid)


def test_flagged_prompts_are_kept_when_a_session_is_long(env: Env) -> None:
    session = one_session()
    for n in range(30):
        session.prompt(f"routine prompt {n} " + "x" * 280)

    session.call("Bash", command="rm -rf build")
    session.interrupt()
    session.prompt("no, keep the build folder")
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "32. [after-interrupt] no, keep the build folder\n" in digest
    assert "more not shown" in digest


def test_slash_commands_and_skill_calls_are_listed_as_skills(
    env: Env,
) -> None:
    session = one_session()
    session.prompt(
        "<command-name>/superpowers:brainstorming</command-name>"
        "<command-message>brainstorming</command-message>"
    )
    session.result(session.call("Skill", skill="dekko:dekko-orient"))
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "SKILLS: dekko:dekko-orient, superpowers:brainstorming\n" in digest


def test_a_command_run_three_times_is_listed_as_a_repeat(env: Env) -> None:
    session = one_session()
    for _ in range(3):
        session.run("uv run pytest -q")
    session.run("git status")
    session.run("git status")
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "- 3x Bash: uv run pytest -q\n" in digest
    assert "git status" not in digest.split("REPEATS:")[1]


def test_edited_files_are_counted(env: Env) -> None:
    session = one_session()
    for _ in range(2):
        call = session.call("Edit", file_path=f"{env.repo}/src/a.py")
        session.result(call)
    session.write(env.sessions)

    env.collect()

    assert "- 2 edits src/a.py\n" in env.digest(session.sid)


def test_counts_line_totals_each_kind(env: Env) -> None:
    session = one_session()
    session.run("npm test", "boom", error=True)
    session.run(
        "git push", "no", error=True, toolDenialKind="automode-blocked"
    )
    session.run("ls")
    session.add("system", subtype="compact_boundary")
    session.result(session.call("Agent", subagent_type="Explore"))
    session.write(env.sessions)

    env.collect()

    expected = (
        "COUNTS: prompts 1, tool calls 4, failed 1, denied 1, "
        "rejected 0, interrupts 0, compactions 1, subagents 1\n"
    )
    assert expected in env.digest(session.sid)


# --- Which records and sessions are in scope --------------------------


def test_records_replayed_by_a_resumed_session_count_once(env: Env) -> None:
    first = one_session("aaaaaaaa-0001")
    first.write(env.sessions, age_days=2)
    resumed = Transcript("bbbbbbbb-0002", start="2026-11-21T10:00:00")
    resumed.records = list(first.records)
    resumed.prompt("carry on")
    resumed.write(env.sessions, age_days=1)

    env.collect()

    digest = env.digest(resumed.sid)
    assert "1. carry on\n" in digest
    assert "fix the parser" not in digest


DREAM_COMMAND = (
    "<command-name>/context-kit:dream</command-name>"
    "<command-message>dream</command-message>"
)


def test_a_dream_turn_is_left_out_of_the_session(env: Env) -> None:
    session = one_session()
    session.prompt(DREAM_COMMAND)
    session.run("python3 dream_digest.py collect", "boom", error=True)
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "1. fix the parser\n" in digest
    assert "FAIL" not in digest


def test_work_after_a_dream_turn_is_read(env: Env) -> None:
    session = one_session()
    session.prompt(DREAM_COMMAND)
    session.run("python3 dream_digest.py collect", "boom", error=True)
    session.prompt("stop, this repo uses pnpm")
    session.run("npm test", "no lockfile", error=True)
    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert "2. stop, this repo uses pnpm\n" in digest
    assert "- FAIL Bash: npm test\n" in digest
    assert "dream_digest.py collect" not in digest


def test_a_session_that_is_only_a_dream_run_is_skipped(env: Env) -> None:
    session = Transcript("aaaaaaaa-0001")
    session.result(session.call("Skill", skill="context-kit:dream"))
    session.run("python3 dream_digest.py mark")
    session.write(env.sessions)

    index = env.collect()

    assert "SESSIONS: 0 analysed" in index
    assert not (env.out / "aaaaaaaa.md").exists()


def test_a_dream_turn_stays_out_once_its_start_is_before_since(
    env: Env,
) -> None:
    session = one_session()
    session.prompt("<command-name>/dream</command-name>")
    session.run("python3 dream_digest.py collect", "boom", error=True)
    session.write(env.sessions)

    index = env.collect("--since", "2026-11-20T10:02:30.000Z")

    assert "SESSIONS: 0 analysed" in index


def write_subagent(
    env: Env, parent: Transcript, agent_type: str
) -> Transcript:
    """A subagent transcript with one failed Read, beside its meta file."""
    agent = Transcript(f"{parent.sid}-agent", start="2026-11-20T10:30:00")
    call = agent.call("Read", file_path="/nope")
    agent.result(call, "File does not exist", error=True)
    for record in agent.records:
        record["sessionId"] = parent.sid
        record["isSidechain"] = True
    folder = env.sessions / parent.sid / "subagents"
    folder.mkdir(parents=True)
    lines = "".join(json.dumps(r) + "\n" for r in agent.records)
    (folder / "agent-a1.jsonl").write_text(lines)
    meta = {"agentType": agent_type}
    (folder / "agent-a1.meta.json").write_text(json.dumps(meta))

    return agent


def test_subagent_failures_are_folded_into_the_parent(env: Env) -> None:
    session = one_session()
    session.write(env.sessions)
    write_subagent(env, session, "Explore")

    env.collect()

    digest = env.digest(session.sid)
    assert "- FAIL [Explore] Read: /nope\n" in digest
    assert "failed 1," in digest


def test_dream_analyst_subagents_are_ignored(env: Env) -> None:
    session = one_session()
    session.write(env.sessions)
    write_subagent(env, session, "context-kit:dream-analyst")

    env.collect()

    assert "FAIL" not in env.digest(session.sid)


def test_subagents_started_during_a_dream_turn_are_ignored(
    env: Env,
) -> None:
    session = one_session()
    session.prompt(DREAM_COMMAND)
    session.write(env.sessions)
    write_subagent(env, session, "general-purpose")

    env.collect()

    assert "FAIL" not in env.digest(session.sid)


def test_subagents_started_after_a_dream_turn_are_read(env: Env) -> None:
    session = one_session()
    session.prompt(DREAM_COMMAND)
    session.prompt("carry on with the parser")
    session.write(env.sessions)
    write_subagent(env, session, "general-purpose")

    env.collect()

    assert "- FAIL [general-purpose] Read: /nope\n" in env.digest(session.sid)


def test_records_at_or_before_since_are_dropped(env: Env) -> None:
    session = Transcript("aaaaaaaa-0001", start="2026-11-20T10:00:00")
    session.prompt("old prompt")
    session.prompt("new prompt")
    session.write(env.sessions)

    env.collect("--since", "2026-11-20T10:01:00.000Z")

    digest = env.digest(session.sid)
    assert "1. new prompt\n" in digest
    assert "old prompt" not in digest


def test_since_with_an_offset_is_compared_in_utc(env: Env) -> None:
    session = Transcript("aaaaaaaa-0001", start="2026-11-20T10:00:00")
    session.prompt("old prompt")
    session.prompt("new prompt")
    session.write(env.sessions)

    env.collect("--since", "2026-11-20T15:01:00+05:00")

    digest = env.digest(session.sid)
    assert "1. new prompt\n" in digest
    assert "old prompt" not in digest


def test_since_without_a_zone_is_utc_when_picking_files(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Written at 11:00 UTC: after 10:00 UTC, before 10:00 at UTC-12.
    path = one_session().write(env.sessions)
    written = datetime(2026, 11, 20, 11, tzinfo=timezone.utc).timestamp()
    os.utime(path, (written, written))
    monkeypatch.setenv("TZ", "Etc/GMT+12")
    time.tzset()
    try:
        index = env.collect("--since", "2026-11-20T10:00:30")
    finally:
        monkeypatch.undo()
        time.tzset()

    assert "SESSIONS: 1 analysed" in index


def test_since_that_is_not_a_time_is_refused(env: Env) -> None:
    with pytest.raises(SystemExit):
        env.collect("--since", "yesterday")


def test_two_sessions_with_one_short_id_keep_both_digests(env: Env) -> None:
    for sid in ("aaaaaaaa-0001", "aaaaaaaa-0002"):
        session = Transcript(sid)
        session.prompt(f"prompt from {sid}")
        session.write(env.sessions)

    env.collect()

    texts = [path.read_text() for path in env.out.glob("*.md")]
    for sid in ("aaaaaaaa-0001", "aaaaaaaa-0002"):
        assert sum(f"prompt from {sid}" in text for text in texts) == 1
    assert sum("SESSION: aaaaaaaa-000" in text for text in texts) == 1


def test_a_memories_file_in_place_of_the_folder_is_an_error(env: Env) -> None:
    (env.repo / ".memories").write_text("")
    one_session().write(env.sessions)
    args = ["collect", "--repo", str(env.repo)]

    code = dream_digest.main([*args, "--transcripts-dir", str(env.sessions)])

    assert code == 1
    assert "Cannot create .memories/dream/" in env.capsys.readouterr().err


def test_mark_makes_the_next_collect_skip_reported_sessions(
    env: Env,
) -> None:
    one_session().write(env.sessions)
    env.collect()

    assert dream_digest.main(["mark", "--repo", str(env.repo)]) == 0
    index = env.collect()

    assert "SESSIONS: 0 analysed" in index


def test_project_slug_replaces_every_non_alphanumeric() -> None:
    slug = dream_digest.project_slug("/Users/a.b/my_repo")

    assert slug == "-Users-a-b-my-repo"


def config_sessions(env: Env, suffix: str = "") -> Path:
    """The folder Claude Code would use for the repo path plus suffix."""
    slug = dream_digest.project_slug(str(env.repo.resolve())) + suffix

    return env.repo.parent / "config" / "projects" / slug


def collect_by_slug(env: Env) -> str:
    """Run collect with no --transcripts-dir, so the slug decides."""
    assert dream_digest.main(["collect", "--repo", str(env.repo)]) == 0

    return env.capsys.readouterr().out


def started_in(session: Transcript, folder: str) -> Transcript:
    """Make a session look as if Claude Code was started in a folder."""
    for record in session.records:
        record["cwd"] = folder

    return session


def test_sessions_are_found_by_the_project_slug(env: Env) -> None:
    started_in(one_session(), str(env.repo.resolve())).write(
        config_sessions(env)
    )

    assert "SESSIONS: 1 analysed" in collect_by_slug(env)


def test_another_repo_with_the_same_slug_is_left_out(env: Env) -> None:
    # /x/app/repo and /x/app-repo are filed under one folder name.
    twin = f"{env.repo.resolve().parent}-repo"
    assert dream_digest.project_slug(twin) == config_sessions(env).name
    started_in(one_session(), twin).write(config_sessions(env))

    assert "SESSIONS: 0 analysed" in collect_by_slug(env)


def test_a_session_that_names_no_folder_is_kept_in_its_own_folder(
    env: Env,
) -> None:
    session = one_session()
    for record in session.records:
        del record["cwd"]
    session.write(config_sessions(env))

    assert "SESSIONS: 1 analysed" in collect_by_slug(env)


def test_a_sibling_repo_sharing_the_slug_prefix_is_left_out(
    env: Env,
) -> None:
    sibling = one_session("bbbbbbbb-0002")
    for record in sibling.records:
        record["cwd"] = f"{env.repo.resolve()}-two"
    sibling.write(config_sessions(env, "-two"))

    assert "SESSIONS: 0 analysed" in collect_by_slug(env)


def test_a_session_started_in_a_subdirectory_is_included(env: Env) -> None:
    nested = one_session("cccccccc-0003")
    for record in nested.records:
        record["cwd"] = f"{env.repo.resolve()}/web"
    nested.write(config_sessions(env, "-web"))

    assert "SESSIONS: 1 analysed" in collect_by_slug(env)


def test_max_sessions_keeps_the_newest(env: Env) -> None:
    one_session("aaaaaaaa-0001").write(env.sessions, age_days=3)
    one_session("bbbbbbbb-0002").write(env.sessions, age_days=2)
    one_session("cccccccc-0003").write(env.sessions, age_days=1)

    env.collect("--max-sessions", "2")

    names = sorted(p.name for p in env.out.glob("*.md"))
    assert names == ["bbbbbbbb.md", "cccccccc.md"]


# --- Bad input, secrets and size --------------------------------------


def test_malformed_lines_are_skipped_and_counted(env: Env) -> None:
    session = one_session()
    path = session.write(env.sessions)
    path.write_text("{not json\n" + path.read_text())

    index = env.collect()

    assert "1. fix the parser\n" in env.digest(session.sid)
    assert "1 malformed" in index


def test_an_unrecognised_format_raises_the_drift_warning(env: Env) -> None:
    env.sessions.mkdir()
    lines = [json.dumps({"kind": "turn", "text": "hi"}) for _ in range(200)]
    (env.sessions / "aaaaaaaa-0001.jsonl").write_text("\n".join(lines))

    index = env.collect()

    assert "WARNING: transcript format" in index


def test_changed_record_keys_raise_the_drift_warning(env: Env) -> None:
    session = Transcript("aaaaaaaa-0001")
    for n in range(20):
        session.prompt(f"prompt {n}")

    for record in session.records:
        record["id"] = record.pop("uuid")

    session.write(env.sessions)

    assert "WARNING: transcript format" in env.collect()


def test_a_session_with_only_bookkeeping_lines_raises_no_warning(
    env: Env,
) -> None:
    env.sessions.mkdir()
    lines = [json.dumps({"type": "mode", "mode": "auto"}) for _ in range(5)]
    (env.sessions / "aaaaaaaa-0001.jsonl").write_text("\n".join(lines))

    index = env.collect()

    assert "SESSIONS: 0 analysed" in index
    assert "WARNING" not in index


def test_a_normal_run_has_no_drift_warning(env: Env) -> None:
    one_session().write(env.sessions)

    assert "WARNING" not in env.collect()


@pytest.mark.parametrize(
    "secret",
    [
        "AKIAIOSFODNN7EXAMPLE",
        "ghp_abcdefghijklmnopqrstuvwxyz0123456789",
        "sk-ant-api03-abcdefghijklmnopqrstuvwxyz",
        "Bearer abcdefghijklmnopqrstuvwxyz012345",
        "API_KEY=hunter2hunter2hunter2",
        'password: "correct horse battery"',
        "-----BEGIN RSA PRIVATE KEY-----",
        "--password hunter2hunter2",
        "https://bob:hunter2hunter2@example.com",
        "xoxb-123456789012-abcdefghij",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc123def456",
        "sk_" + "live_abcdefghijklmnopqrstuvwx",
        "rk_" + "test_abcdefghijklmnopqrstuvwx",
        "https://hooks.slack.com/services/T0AB1CD2E/B0FG3HI4J/abcdefghij",
        "mysql -uroot -phunter2hunter2 app",
    ],
)
def test_secret_shaped_strings_never_reach_a_digest(
    env: Env, secret: str
) -> None:
    session = one_session()
    session.prompt(f"use {secret} for the deploy")
    session.run(f"curl -H '{secret}' example.com", secret, error=True)
    session.write(env.sessions)

    index = env.collect()

    digest = env.digest(session.sid)
    payload = secret.split("=")[-1].split(": ")[-1].strip('"')
    assert payload not in digest
    assert payload not in index
    assert "[REDACTED]" in digest


def test_mysql_p_before_a_space_prompts_and_keeps_the_database() -> None:
    assert (
        dream_digest.redact("mysql -u root -p app") == "mysql -u root -p app"
    )


def test_a_long_run_of_jwt_lookalikes_is_redacted_in_linear_time() -> None:
    # \b matched before every eyJ after a dash, each start scanning on.
    text = "eyJ-" * 20_000

    started = time.perf_counter()
    dream_digest.redact(text)

    assert time.perf_counter() - started < 1


def test_a_secret_cut_off_by_a_length_limit_leaves_nothing_behind(
    env: Env,
) -> None:
    token = "ghp_abcdefghijklmnopqrstuvwxyz0123456789"
    session = one_session()
    session.prompt("x" * 290 + " " + token)
    session.run(
        "echo " + "y" * 105 + " " + token, "z" * 150 + " " + token, True
    )
    session.write(env.sessions)

    env.collect()

    assert "ghp_" not in env.digest(session.sid)


def test_events_use_the_room_that_short_prompts_leave(env: Env) -> None:
    session = one_session()
    for n in range(20):
        session.run(f"cmd-{n} " + "y" * 60, "z" * 60, error=True)

    session.write(env.sessions)

    env.collect()

    digest = env.digest(session.sid)
    assert digest.count("- FAIL") == 20
    assert "more not shown" not in digest


def test_a_digest_is_capped_at_six_kilobytes(env: Env) -> None:
    session = one_session()
    for n in range(300):
        session.prompt(f"prompt {n} " + "x" * 400)
        session.run(f"cmd-{n} " + "y" * 300, "z" * 500, error=True)
    session.write(env.sessions)

    env.collect()

    size = (env.out / "aaaaaaaa.md").stat().st_size
    assert size <= 6000


# --- The index --------------------------------------------------------


def test_index_counts_the_sessions_a_command_failed_in(env: Env) -> None:
    for n, fails in enumerate([True, True, False]):
        session = one_session(f"{n}aaaaaaa-000{n}")
        session.run(f"cd {env.repo} && npm test --watch=false", "boom", fails)
        session.write(env.sessions)

    index = env.collect()

    assert "- Bash `npm test --watch=false`: 2 of 3 sessions\n" in index


def test_index_keeps_one_command_run_in_two_folders_apart(env: Env) -> None:
    for n, folder in enumerate(["frontend", "backend"]):
        session = one_session(f"{n}aaaaaaa-000{n}")
        session.run(f"cd {folder} && npm test", "boom", error=True)
        session.write(env.sessions)

    index = env.collect()

    assert "FAILED IN 2+ SESSIONS" not in index


def test_index_batches_digests_twenty_at_a_time(env: Env) -> None:
    for n in range(45):
        one_session(f"{n:08d}-s").write(env.sessions)

    index = env.collect("--max-sessions", "45")

    batches = index.split("BATCHES:\n")[1].splitlines()
    sizes = [len(line.split(": ")[1].split()) for line in batches[:3]]
    assert sizes == [20, 20, 5]


def test_index_batches_stay_under_eighty_kilobytes(env: Env) -> None:
    for n in range(19):
        session = one_session(f"{n:08d}-s")
        for step in range(40):
            session.prompt(f"prompt {step} " + "x" * 400)
            session.run(f"cmd-{step} " + "y" * 300, "z" * 500, error=True)

        session.write(env.sessions)

    index = env.collect()

    batches = index.split("BATCHES:\n")[1].splitlines()
    sizes = [len(line.split(": ")[1].split()) for line in batches]
    assert sum(sizes) == 19
    assert sizes[0] < 19


def test_digests_from_an_earlier_run_are_cleared(env: Env) -> None:
    one_session().write(env.sessions)
    env.out.mkdir(parents=True)
    (env.out / "0ld0ld00.md").write_text("SESSION: stale\n")

    env.collect()

    assert not (env.out / "0ld0ld00.md").exists()


def snapshot(root: Path) -> dict[Path, bytes]:
    """Every file under a folder with its content."""
    return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_collect_changes_nothing_outside_the_dream_folder(env: Env) -> None:
    one_session().write(env.sessions)
    (env.repo / "CLAUDE.md").write_text("# App\n")
    (env.repo / ".memories").mkdir()
    (env.repo / ".memories" / "gotchas.md").write_text("- **Trap**: x\n")
    before = snapshot(env.repo.parent)

    env.collect()

    after = snapshot(env.repo.parent)
    paths = before.keys() | after.keys()
    changed = {p for p in paths if before.get(p) != after.get(p)}
    dream = env.repo / ".memories" / "dream"
    assert changed
    assert all(dream in p.parents for p in changed)


def test_the_dream_folder_ignores_itself(env: Env) -> None:
    one_session().write(env.sessions)

    env.collect()

    ignore = env.repo / ".memories" / "dream" / ".gitignore"
    assert ignore.read_text() == "*\n"


def test_index_prints_the_steering_file(env: Env) -> None:
    one_session().write(env.sessions)
    (env.repo / ".memories").mkdir()
    steering = "## Ignore\n- 2026-12-01: lint noise\n"
    (env.repo / ".memories" / "dream-steering.md").write_text(steering)

    assert "- 2026-12-01: lint noise\n" in env.collect()


def test_index_points_at_a_report_with_pending_proposals(env: Env) -> None:
    one_session().write(env.sessions)
    dream = env.repo / ".memories" / "dream"
    dream.mkdir(parents=True)
    report = "### 1. A [applied]\n### 2. B [pending]\n### 3. C [pending]\n"
    (dream / "2026-12-01.md").write_text(report)

    index = env.collect()

    assert "PENDING REPORT: .memories/dream/2026-12-01.md (2 pending)" in index


def test_stale_refs_lists_a_path_that_no_longer_exists(env: Env) -> None:
    (env.repo / "src").mkdir()
    (env.repo / "src" / "kept.py").write_text("")
    (env.repo / "CLAUDE.md").write_text(
        "Parser lives in `src/parser.py`.\nHelpers in `src/kept.py`.\n"
    )

    refs = dream_digest.stale_refs(env.repo)

    assert refs == ["CLAUDE.md:1 `src/parser.py`"]


def test_stale_refs_skips_tokens_that_are_not_repo_paths(env: Env) -> None:
    (env.repo / "CLAUDE.md").write_text(
        "See `aahlijia/dekko`, run `uv run pytest`, read `~/.claude/x.md`.\n"
        "Branch `archive/feature-1.9.2`, pattern `src/*.py`.\n"
    )

    assert dream_digest.stale_refs(env.repo) == []


def test_mark_without_a_collect_fails(env: Env) -> None:
    assert dream_digest.main(["mark", "--repo", str(env.repo)]) == 1


def test_a_second_report_on_one_day_gets_its_own_name(env: Env) -> None:
    one_session().write(env.sessions)
    dream = env.repo / ".memories" / "dream"
    dream.mkdir(parents=True)
    today = datetime.now().strftime("%Y-%m-%d")
    (dream / f"{today}.md").write_text("### 1. A [applied]\n")

    index = env.collect()

    assert f"NEXT REPORT: .memories/dream/{today}-2.md\n" in index


def test_a_custom_out_folder_leaves_the_repo_untouched(env: Env) -> None:
    one_session().write(env.sessions)
    scratch = env.repo.parent / "scratch"

    scratch.mkdir()
    (scratch / "notes.md").write_text("mine\n")

    env.collect("--out", str(scratch))

    assert (scratch / "aaaaaaaa.md").is_file()
    assert (scratch / "notes.md").read_text() == "mine\n"
    assert not (env.repo / ".memories").exists()


def tracked_repo(env: Env, *files: str) -> None:
    """Make the test repo a git repo that tracks the given files."""
    for name in files:
        path = env.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")

    subprocess.run(["git", "init", "-q"], cwd=env.repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=env.repo, check=True)


def commit_all(env: Env) -> None:
    """Commit everything in the test repo, whatever the user's git config."""
    subprocess.run(["git", "add", "-A"], cwd=env.repo, check=True)
    config = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    config += ["-c", "commit.gpgsign=false"]
    subprocess.run(
        ["git", *config, "commit", "-q", "--no-verify", "-m", "step"],
        cwd=env.repo,
        check=True,
    )


def test_stale_refs_flag_only_paths_the_repo_once_had(env: Env) -> None:
    tracked_repo(env, "src/old.py", "src/kept.py")
    commit_all(env)
    (env.repo / "src" / "old.py").unlink()
    commit_all(env)
    (env.repo / "CLAUDE.md").write_text(
        "Moved: `src/old.py`. Kept: `src/kept.py`.\n"
        "Not repo paths: `origin/release-1.x`, `github.com/a/b.git`, "
        "`dist/`, `test/`.\n"
    )

    assert dream_digest.stale_refs(env.repo) == ["CLAUDE.md:1 `src/old.py`"]


def test_stale_refs_read_brackets_in_a_past_path_literally(env: Env) -> None:
    tracked_repo(env, "pages/[id].tsx", "pages/index.tsx")
    commit_all(env)
    (env.repo / "pages" / "[id].tsx").unlink()
    commit_all(env)
    (env.repo / "CLAUDE.md").write_text("Route: `pages/[id].tsx`.\n")

    assert dream_digest.stale_refs(env.repo) == [
        "CLAUDE.md:1 `pages/[id].tsx`"
    ]


def test_stale_refs_accepts_a_path_given_from_a_subfolder(env: Env) -> None:
    tracked_repo(env, "src/pkg/core/util.py")
    (env.repo / "CLAUDE.md").write_text(
        "Helpers: `core/util.py` in `pkg/core/`. Gone: `core/gone.py`.\n"
    )

    assert dream_digest.stale_refs(env.repo) == ["CLAUDE.md:1 `core/gone.py`"]


def test_stale_refs_skips_the_files_save_rewrites(env: Env) -> None:
    memories = env.repo / ".memories"
    memories.mkdir()
    (memories / "current_state.md").write_text("Next: `src/gone.py`\n")
    (memories / "gotchas.md").write_text("- **Trap**: see `src/gone.py`\n")

    refs = dream_digest.stale_refs(env.repo)

    assert refs == [".memories/gotchas.md:1 `src/gone.py`"]


# --- Found in review --------------------------------------------------


@pytest.mark.parametrize(
    ("text", "payload"),
    [
        ('{\\"password\\": \\"hunter2hunter2\\"}', "hunter2hunter2"),
        ("redis://:hunter2hunter2@cache:6379/0", "hunter2hunter2"),
        ("postgres://app:hunter2/hunter3@db/prod", "hunter3"),
        ("curl -u admin:hunter2hunter2 https://example.com", "hunter2hunter2"),
        ("docker login -u bob -p hunter2hunter2 ghcr.io", "hunter2hunter2"),
        ("sshpass -p hunter2hunter2 ssh deploy@host", "hunter2hunter2"),
        ("PASSWORD=hunter2,hunter3", "hunter3"),
        ('password="hunter2\\"hunter3"', "hunter3"),
        ("DB_PASS=hunter2hunter2", "hunter2hunter2"),
        ("credentials=hunter2hunter2", "hunter2hunter2"),
        ("NPM_AUTH=hunter2hunter2", "hunter2hunter2"),
        (
            "-----BEGIN PGP PRIVATE KEY BLOCK-----\nlQOYhunter2\n"
            "-----END PGP PRIVATE KEY BLOCK-----",
            "lQOYhunter2",
        ),
        (
            "-----BEGIN RSA PRIVATE KEY-----\nMIIEhunter2\n"
            "-----END RSA PRIVATE KEY-----",
            "MIIEhunter2",
        ),
    ],
)
def test_credentials_in_commands_and_config_never_reach_a_digest(
    env: Env, text: str, payload: str
) -> None:
    session = one_session()
    session.prompt(f"run this: {text}")
    session.run(f"deploy {text}", text, error=True)
    session.write(env.sessions)

    index = env.collect()

    assert payload not in env.digest(session.sid)
    assert payload not in index


def test_a_url_with_a_port_keeps_its_path(env: Env) -> None:
    session = one_session()
    url = "http://localhost:3000/@vite/client"
    session.run(f"curl {url}", "refused", error=True)
    session.write(env.sessions)

    env.collect()

    assert url in env.digest(session.sid)


def test_a_secret_is_never_cut_in_half_wherever_a_command_is_shown(
    env: Env,
) -> None:
    token = "ghp_abcdefghijklmnopqrstuvwxyz0123456789"
    for sid in ("aaaaaaaa-0001", "bbbbbbbb-0002"):
        session = one_session(sid)
        session.run("deploy " + "z" * 100 + " " + token, "boom", error=True)
        session.run("echo " + "y" * 65 + " " + token)
        for _ in range(3):
            session.run("echo " + "r" * 105 + " " + token)
        path = "/srv/" + "d" * 105 + "/" + token + ".env"
        session.result(session.call("Edit", file_path=path))
        session.write(env.sessions)

    index = env.collect()

    assert "FAILED IN 2+ SESSIONS:" in index
    assert "ghp_" not in index
    for sid in ("aaaaaaaa-0001", "bbbbbbbb-0002"):
        digest = env.digest(sid)
        assert "ghp_" not in digest
        assert "    then: " in digest
        assert "REPEATS:" in digest
        assert "EDITS:" in digest


def write_steering(env: Env, text: str) -> None:
    """Write the repo's dream steering file."""
    (env.repo / ".memories").mkdir(exist_ok=True)
    (env.repo / ".memories" / "dream-steering.md").write_text(text)


def test_thirty_ignored_patterns_are_all_shown(env: Env) -> None:
    one_session().write(env.sessions)
    reason = "already blocked by a rule, no need to say it twice in the file"
    lines = [f"- 2026-12-01: pattern {n} ({reason})" for n in range(30)]
    write_steering(env, "## Ignore\n" + "\n".join(lines) + "\n")

    index = env.collect()

    assert all(line in index for line in lines)


def test_a_steering_file_too_long_to_show_points_at_the_rest(
    env: Env,
) -> None:
    one_session().write(env.sessions)
    lines = [f"- 2026-12-01: pattern {n} of many, end" for n in range(400)]
    write_steering(env, "## Ignore\n" + "\n".join(lines) + "\n")

    index = env.collect()

    assert "read .memories/dream-steering.md for the rest" in index
    shown = [line for line in index.splitlines() if line.startswith("- ")]
    assert shown
    assert all(line.endswith(", end") for line in shown)


def test_a_secret_in_the_steering_file_is_never_cut_in_half(
    env: Env,
) -> None:
    one_session().write(env.sessions)
    token = "ghp_abcdefghijklmnopqrstuvwxyz0123456789"
    # One long line, so the cut cannot fall on a line end.
    filler = "x" * (dream_digest.STEERING_CHARS - 13)
    write_steering(env, f"- {filler} {token}\n- more\n")

    assert "ghp_" not in env.collect()


def test_sessions_over_the_limit_are_read_by_the_next_run(env: Env) -> None:
    one_session("aaaaaaaa-0001").write(env.sessions, age_days=3)
    one_session("bbbbbbbb-0002").write(env.sessions, age_days=2)
    one_session("cccccccc-0003").write(env.sessions, age_days=1)

    first = env.collect("--max-sessions", "2")
    assert dream_digest.main(["mark", "--repo", str(env.repo)]) == 0
    second = env.collect("--max-sessions", "2")

    assert "1 older left for the next run" in first
    assert "SESSIONS: 1 analysed" in second
    assert "1. fix the parser\n" in env.digest("aaaaaaaa-0001")


def test_the_index_counts_sessions_carried_over_from_the_backlog(
    env: Env,
) -> None:
    one_session("aaaaaaaa-0001").write(env.sessions, age_days=3)
    one_session("bbbbbbbb-0002").write(env.sessions, age_days=2)

    first = env.collect("--max-sessions", "1")
    assert dream_digest.main(["mark", "--repo", str(env.repo)]) == 0
    second = env.collect("--max-sessions", "1")

    assert "0 carried over from the last run" in first
    assert "1 carried over from the last run" in second


def test_a_session_left_for_later_is_read_only_once(env: Env) -> None:
    one_session("aaaaaaaa-0001").write(env.sessions, age_days=2)
    one_session("bbbbbbbb-0002").write(env.sessions, age_days=1)
    for _ in range(2):
        env.collect("--max-sessions", "1")
        assert dream_digest.main(["mark", "--repo", str(env.repo)]) == 0

    assert "SESSIONS: 0 analysed" in env.collect("--max-sessions", "1")


def test_a_broken_character_does_not_stop_the_run(env: Env) -> None:
    for sid in ("aaaaaaaa-0001", "bbbbbbbb-0002"):
        session = one_session(sid)
        session.prompt("deploy \ud83d now")
        session.run("npm test \ud83d", "boom \ud83d", error=True)
        session.write(env.sessions)

    index = env.collect()

    assert "SESSIONS: 2 analysed" in index
    assert "FAILED IN 2+ SESSIONS:" in index
    assert "2. deploy" in env.digest("aaaaaaaa-0001")


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_an_unreadable_transcript_is_counted_and_skipped(env: Env) -> None:
    one_session("aaaaaaaa-0001").write(env.sessions)
    locked = one_session("bbbbbbbb-0002").write(env.sessions)
    locked.chmod(0)

    try:
        index = env.collect()
    finally:
        locked.chmod(0o644)

    assert "SESSIONS: 1 analysed" in index
    assert "1 unreadable" in index


def test_an_unexpected_field_type_does_not_lose_the_prompt(env: Env) -> None:
    session = one_session()
    session.prompt("second prompt", promptSource={"kind": "typed"})
    session.write(env.sessions)

    env.collect()

    assert "2. second prompt\n" in env.digest(session.sid)


def test_mark_keeps_what_was_written_while_the_dream_ran(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = iter(f"2020-01-0{day}T00:00:00.000Z" for day in range(1, 9))
    monkeypatch.setattr(dream_digest, "now_iso", lambda: next(clock))
    old = Transcript("aaaaaaaa-0001", start="2019-06-01T10:00:00")
    old.prompt("fix the parser")
    old.write(env.sessions)
    env.collect()
    late = Transcript("bbbbbbbb-0002", start="2020-01-01T00:10:00")
    late.prompt("typed while the dream was running")
    late.write(env.sessions)

    assert dream_digest.main(["mark", "--repo", str(env.repo)]) == 0

    assert "SESSIONS: 1 analysed" in env.collect()
    assert "typed while the dream" in env.digest(late.sid)


def test_the_stamp_is_taken_before_any_session_is_read(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = ["2020-01-01T00:00:00.000Z"]
    read = dream_digest.load_session

    def slow_read(*args: object) -> object:
        now[0] = "2020-01-02T00:00:00.000Z"

        return read(*args)

    monkeypatch.setattr(dream_digest, "now_iso", lambda: now[0])
    monkeypatch.setattr(dream_digest, "load_session", slow_read)
    one_session().write(env.sessions)

    env.collect()

    stamp = (env.out / "collect_started").read_text().strip()
    assert stamp == "2020-01-01T00:00:00.000Z"


# --- Found in the first real run --------------------------------------


def test_stale_refs_resolve_a_path_under_a_folder_the_context_names(
    env: Env,
) -> None:
    # Ignored folders are missing from git ls-files; the docs name them.
    reports = env.repo / ".testing" / "reports"
    for folder in ("v0", "v1/round1.9", "v1/round1.10"):
        (reports / folder).mkdir(parents=True)
    (env.repo / "CLAUDE.md").write_text(
        "Reports: `.testing/reports/`, "
        "newest `.testing/reports/v1/round1.10/`.\n"
    )
    (env.repo / ".memories").mkdir()
    (env.repo / ".memories" / "gotchas.md").write_text(
        "- Baseline in `v0/`, tracks in `round1.9/`, plan in `v2/`.\n"
    )

    refs = dream_digest.stale_refs(env.repo)

    assert refs == [".memories/gotchas.md:1 `v2/`"]


def test_stale_refs_skip_the_decision_log_but_use_its_folders(
    env: Env,
) -> None:
    # Old paths in a decision log are history: rejected or superseded.
    (env.repo / "docs" / "v0").mkdir(parents=True)
    (env.repo / ".memories").mkdir()
    (env.repo / ".memories" / "decisions.md").write_text(
        "- Reports in `docs/`. **Rejected:** `plugins/dekko/`.\n"
    )
    (env.repo / ".memories" / "gotchas.md").write_text(
        "- Baseline in `v0/`. Gone: `src/gone.py`.\n"
    )

    refs = dream_digest.stale_refs(env.repo)

    assert refs == [".memories/gotchas.md:1 `src/gone.py`"]


def test_stale_refs_flag_a_path_too_long_to_exist(env: Env) -> None:
    long = "a" * 300
    (env.repo / "CLAUDE.md").write_text(f"See `{long}/x.py` and `{long}/`.\n")

    refs = dream_digest.stale_refs(env.repo)

    assert refs == [f"CLAUDE.md:1 `{long}/x.py`", f"CLAUDE.md:1 `{long}/`"]


def test_collect_says_how_many_stale_refs_were_cut(env: Env) -> None:
    one_session().write(env.sessions)
    lines = "".join(f"`src/gone{n}.py`\n" for n in range(10))
    (env.repo / "CLAUDE.md").write_text(lines)

    index = env.collect()

    assert "- CLAUDE.md:8 `src/gone7.py`\n(2 more not shown)\n" in index


def test_a_session_with_no_prompt_and_nothing_wrong_is_not_analysed(
    env: Env,
) -> None:
    quiet = Transcript("aaaaaaaa-0001")
    quiet.run("ls")
    quiet.write(env.sessions)
    failing = Transcript("bbbbbbbb-0002")
    failing.run("ls .claude", "Exit code 1", error=True)
    failing.write(env.sessions)

    index = env.collect()

    quiet_count = "1 with no prompt and nothing gone wrong"
    assert f"SESSIONS: 1 analysed, {quiet_count}" in index
    assert not (env.out / "aaaaaaaa.md").exists()


# --- Earlier reports: fixes that did not stick, items below threshold --


def write_report(env: Env, name: str, text: str) -> None:
    """An earlier dream report in the dream folder."""
    dream = env.repo / ".memories" / "dream"
    dream.mkdir(parents=True, exist_ok=True)
    (dream / name).write_text(text)


def failing_session(sid: str, start: str, error: str) -> Transcript:
    """A session whose one command failed with the given error."""
    session = Transcript(sid, start)
    session.prompt("list the tests")
    session.run("ls tests/*.snap", error, error=True)

    return session


APPLIED_GLOB_FIX = (
    "### 1. Quote globs in zsh [applied]\n- **Match:** `no matches found`\n"
)


def test_an_applied_fix_whose_failure_came_back_is_reported(
    env: Env,
) -> None:
    write_report(env, "2026-11-25.md", APPLIED_GLOB_FIX)
    later = failing_session(
        "aaaaaaaa-0001", "2026-11-28T10:00:00", "zsh: no matches found: x"
    )
    later.write(env.sessions)
    one_session("bbbbbbbb-0002").write(env.sessions)

    index = env.collect()

    assert "RECURRED AFTER FIX:\n" in index
    fix = "2026-11-25.md #1 Quote globs in zsh"
    assert f"- {fix}: `no matches found` in 1 of 2 sessions\n" in index


def test_a_fix_that_changed_the_failure_text_is_still_tracked(
    env: Env,
) -> None:
    # A hook fix changes the failure's text: "no matches found" becomes
    # the hook's own denial.
    report = (
        "### 1. Quote globs in zsh [applied]\n"
        "- **Match:** `no matches found` or `quote the glob`\n"
    )
    write_report(env, "2026-11-25.md", report)
    denied = (
        "PreToolUse:Bash hook error: zsh: quote the glob (--include='*.ts')"
    )
    failing_session("aaaaaaaa-0001", "2026-11-28T10:00:00", denied).write(
        env.sessions
    )

    index = env.collect()

    assert "RECURRED AFTER FIX:\n" in index
    assert "`quote the glob` in 1 of 1 sessions" in index


def test_a_fix_lists_only_the_texts_that_turned_up(env: Env) -> None:
    report = (
        "### 1. Quote globs in zsh [applied]\n"
        "- **Match:** `no matches found` or `quote the glob`\n"
    )
    write_report(env, "2026-11-25.md", report)
    failing_session(
        "aaaaaaaa-0001", "2026-11-28T10:00:00", "zsh: no matches found: *.ts"
    ).write(env.sessions)
    failing_session(
        "aaaaaaaa-0002", "2026-11-29T10:00:00", "hook: quote the glob"
    ).write(env.sessions)

    index = env.collect()

    assert "`no matches found` or `quote the glob` in 2 of 2 sessions" in index


def test_a_failure_from_before_the_fix_is_not_a_recurrence(
    env: Env,
) -> None:
    write_report(env, "2026-11-25.md", APPLIED_GLOB_FIX)
    earlier = failing_session(
        "aaaaaaaa-0001", "2026-11-24T10:00:00", "zsh: no matches found: x"
    )
    earlier.write(env.sessions)

    index = env.collect()

    assert "RECURRED AFTER FIX" not in index


def test_a_pending_or_rejected_proposal_is_not_checked(env: Env) -> None:
    report = APPLIED_GLOB_FIX.replace("[applied]", "[rejected]")
    write_report(env, "2026-11-25.md", report)
    later = failing_session(
        "aaaaaaaa-0001", "2026-11-28T10:00:00", "zsh: no matches found: x"
    )
    later.write(env.sessions)

    index = env.collect()

    assert "RECURRED AFTER FIX" not in index


def quiet_sessions(env: Env, count: int, day: str = "2026-11-28") -> None:
    """count sessions on day where nothing failed."""
    for n in range(count):
        session = Transcript(f"aaaaaaaa-{n:04d}", f"{day}T10:00:00")
        session.prompt("fix the parser")
        session.write(env.sessions)


def test_an_applied_fix_nothing_tripped_since_is_reported_quiet(
    env: Env,
) -> None:
    write_report(env, "2026-11-20.md", APPLIED_GLOB_FIX)
    quiet_sessions(env, 5)

    index = env.collect("--since", "2026-11-26T00:00:00.000Z")

    assert "QUIET SINCE APPLIED" in index
    assert "- 2026-11-20.md #1 Quote globs in zsh: 0 of 5 sessions\n" in index


def test_the_quiet_list_is_cut_like_stale_refs(env: Env) -> None:
    fixes = "".join(
        f"### {n}. Fix {n} [applied]\n- **Match:** `error {n}`\n"
        for n in range(1, 11)
    )
    write_report(env, "2026-11-20.md", fixes)
    quiet_sessions(env, 5)

    index = env.collect("--since", "2026-11-26T00:00:00.000Z")

    assert "#8 Fix 8" in index
    assert "#9 Fix 9" not in index
    assert "(2 more not shown)" in index


def test_a_quiet_fix_needs_five_sessions_of_evidence(env: Env) -> None:
    write_report(env, "2026-11-20.md", APPLIED_GLOB_FIX)
    quiet_sessions(env, 4)

    index = env.collect("--since", "2026-11-26T00:00:00.000Z")

    assert "QUIET SINCE APPLIED" not in index


def test_a_fix_applied_inside_the_window_is_not_quiet_yet(env: Env) -> None:
    write_report(env, "2026-11-27.md", APPLIED_GLOB_FIX)
    quiet_sessions(env, 5)

    index = env.collect("--since", "2026-11-26T00:00:00.000Z")

    assert "QUIET SINCE APPLIED" not in index


def test_a_fix_that_recurred_is_not_quiet(env: Env) -> None:
    write_report(env, "2026-11-20.md", APPLIED_GLOB_FIX)
    quiet_sessions(env, 4)
    failing_session(
        "bbbbbbbb-0001", "2026-11-28T10:00:00", "zsh: no matches found: x"
    ).write(env.sessions)

    index = env.collect("--since", "2026-11-26T00:00:00.000Z")

    assert "QUIET SINCE APPLIED" not in index
    assert "RECURRED AFTER FIX:\n" in index


APPLIED_WITHOUT_MATCH = (
    "### 1. Name the split schema [applied]\n"
    "- **Target:** CLAUDE.md\n"
    "- **Prevalence:** 4 of 30 sessions\n"
    "\n"
    "### 2. No filler calls [applied]\n"
    "- **Match:** none (the calls succeed)\n"
    "\n"
    "### 3. Quote globs in zsh [applied]\n"
    "- **Match:** `no matches found`\n"
    "\n"
    "### 4. A release skill [rejected]\n"
    "- **Match:** none\n"
)


def test_applied_fixes_without_match_text_are_listed_as_untracked(
    env: Env,
) -> None:
    write_report(env, "2026-11-20.md", APPLIED_WITHOUT_MATCH)
    quiet_sessions(env, 5)

    index = env.collect("--since", "2026-11-26T00:00:00.000Z")
    untracked = index.split("APPLIED, NOT TRACKED")[1].split("NEXT REPORT")[0]

    assert "- 2026-11-20.md #1 Name the split schema\n" in untracked
    assert "- 2026-11-20.md #2 No filler calls\n" in untracked
    assert "Quote globs" not in untracked
    assert "release skill" not in untracked


def test_an_untracked_fix_inside_the_window_is_not_listed_yet(
    env: Env,
) -> None:
    write_report(env, "2026-11-27.md", APPLIED_WITHOUT_MATCH)
    quiet_sessions(env, 5)

    index = env.collect("--since", "2026-11-26T00:00:00.000Z")

    assert "APPLIED, NOT TRACKED" not in index


def test_an_untracked_fix_a_recent_report_checked_is_skipped(
    env: Env,
) -> None:
    write_report(env, "2026-10-01.md", APPLIED_WITHOUT_MATCH)
    checked = "## Quiet rules\n- 2026-10-01.md #{} a rule: still holds\n"
    today = datetime.now(timezone.utc).date()
    recent = (today - timedelta(days=9)).isoformat()
    long_ago = (today - timedelta(days=45)).isoformat()
    write_report(env, f"{recent}.md", checked.format(1))
    write_report(env, f"{long_ago}.md", checked.format(2))
    quiet_sessions(env, 5)

    index = env.collect("--since", "2026-11-26T00:00:00.000Z")

    assert "#1 Name the split schema" not in index
    assert "- 2026-10-01.md #2 No filler calls\n" in index


BELOW = (
    "## Below threshold\n"
    "- gh pr merge denied by auto mode, match `gh pr merge` "
    "(2 sessions, `aaaa`, `bbbb`)\n"
    "- slow test run (1 session, `cccc`)\n"
)


def test_a_below_threshold_item_seen_again_adds_up_across_runs(
    env: Env,
) -> None:
    write_report(env, "2026-11-25.md", "# Dream report\n" + BELOW)
    session = Transcript("dddddddd-0001", "2026-11-28T10:00:00")
    session.prompt("merge it")
    session.run("gh pr merge 12 --rebase", "denied", error=True)
    session.write(env.sessions)

    index = env.collect()

    assert "BELOW THRESHOLD BEFORE (2026-11-25.md):\n" in index
    merge = "- gh pr merge denied by auto mode: 2 before, 1 now, 3 sessions\n"
    assert merge in index
    assert "- slow test run: 1 before, no match text\n" in index


def test_below_threshold_items_come_from_the_newest_report_only(
    env: Env,
) -> None:
    write_report(
        env, "2026-11-20.md", BELOW.replace("2 sessions", "1 session")
    )
    write_report(env, "2026-11-25.md", BELOW)
    one_session().write(env.sessions)

    index = env.collect()

    assert "BELOW THRESHOLD BEFORE (2026-11-25.md):\n" in index
    assert "2 before, 0 now, 2 sessions" in index
    assert "1 before, 0 now" not in index


def test_eval_transcripts_folder_is_read_like_transcripts_dir(
    env: Env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The plugin-eval sandbox can't read its config folder and passes only
    # EVAL_* variables, so a /dream case names its fixtures this way.
    session = one_session()
    session.write(env.sessions)
    monkeypatch.setenv("EVAL_DREAM_TRANSCRIPTS", str(env.sessions))

    assert dream_digest.main(["collect", "--repo", str(env.repo)]) == 0

    assert "SESSIONS: 1 analysed" in env.capsys.readouterr().out

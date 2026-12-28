#!/usr/bin/env python3
"""Extract every failed or denied tool call, and every time memory was shown.

Main session and subagents both. Raw transcripts in, redacted JSONL out.

Usage:
    failures.py OUT_DIR PROJECT_DIR...
        # PROJECT_DIR = ~/.claude/projects/<slug>
    failures.py --selftest

For each project, under OUT_DIR/<repo>/:
  failures.jsonl  one row per failed, denied or rejected tool call:
                  time, session, agent ("" = main), tool, target, outcome,
                  denial, error
  shown.jsonl     one row per time memory reached the main thread:
                  time, session, source (digest | load | read | compact), text
Stdlib only; reuses dream_digest's transcript reader and redactor.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "scripts"))

import dream_digest as dd  # noqa: E402
import kit_events as k  # noqa: E402

# Long enough for any error seen (longest 10,779): recurrence.py searches this
# text, and a cut at 600 once hid 58 of 82 glob failures.
TARGET_CHARS = 4000
ERROR_CHARS = 20000
SHOWN_CHARS = 30000
LOAD_SKILL = "/skills/load"
# kit_events.records skips system records, which carry compaction marks
WANTED = re.compile(r'"type":\s?"(?:user|assistant|attachment|system)"')
SKILL_BASE = "Base directory for this skill:"


def failure_rows(path: Path, repo: str, seen: set[str]) -> list[dict]:
    """Failed, denied and rejected calls of one session and its subagents."""
    session = dd.load_session(path, "", seen, dd.Stats())
    return [
        {
            "repo": repo,
            "session": session.sid,
            "time": c.time,
            "agent": c.agent,
            "tool": c.tool,
            "target": dd.clean(c.text, TARGET_CHARS),
            "outcome": c.outcome,
            "denial": c.denial,
            "error": dd.clean(c.error, ERROR_CHARS),
        }
        for c in session.calls
        if c.outcome in dd.LABELS
    ]


def _shown(r: dict, sid: str, source: str, text: object) -> dict:
    return {
        "session": sid,
        "time": str(r.get("timestamp", "")),
        "source": source,
        "text": dd.redact(str(text))[:SHOWN_CHARS],
    }


def _reads_memory(b: dict) -> bool:
    inp = b.get("input") or {}
    if b.get("name") == "Read":
        return bool(k.MEMORY_PATH.search(str(inp.get("file_path", ""))))
    cmd = str(inp.get("command", ""))
    if b.get("name") != "Bash" or not k.MEMORY_PATH.search(cmd + " x"):
        return False
    mcs = k.MCS.search(cmd)
    if mcs:
        return mcs.group(1) in ("load", "digest", "save", "audit")
    return ".memories" in cmd and not k.MEMORY_WRITE.search(cmd)


def _records(path: Path) -> list[dict]:
    out = []
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if WANTED.search(line):
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    return out


def _shown_one(r: dict, sid: str, reads: set) -> list[dict]:
    """The memory rows one main-thread record adds."""
    a = r.get("attachment")
    if isinstance(a, dict) and k._is_session_start_hook(a):
        hit = k.DIGEST_MARK in str(a.get("content", ""))
        return [_shown(r, sid, "digest", a["content"])] if hit else []
    if r.get("type") == "system":
        hit = r.get("subtype") == dd.COMPACTION
        return [_shown(r, sid, "compact", "")] if hit else []
    c = (r.get("message") or {}).get("content")
    blocks = (
        [b for b in c if isinstance(b, dict)] if isinstance(c, list) else []
    )
    if r.get("type") == "assistant":
        reads.update(
            b.get("id")
            for b in blocks
            if b.get("type") == "tool_use" and _reads_memory(b)
        )
        return []
    text = k.text_of(c)
    rows = []
    if r.get("isMeta") and SKILL_BASE in text and LOAD_SKILL in text:
        rows.append(_shown(r, sid, "load", text))
    rows.extend(
        _shown(r, sid, "read", k.text_of(b.get("content")))
        for b in blocks
        if b.get("type") == "tool_result"
        and b.get("tool_use_id") in reads
        and not b.get("is_error")
    )
    return rows


def shown_rows(path: Path) -> list[dict]:
    """Memory text that reached the main thread, plus compaction marks."""
    reads: set = set()
    return [
        row
        for r in _records(path)
        if not r.get("isSidechain")
        for row in _shown_one(r, path.stem, reads)
    ]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def run(out: Path, project_dirs: list[Path]) -> None:
    for d in project_dirs:
        repo = k.repo_name(d)
        files = sorted(d.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
        seen: set[str] = set()
        fails = [row for f in files for row in failure_rows(f, repo, seen)]
        shown = [row for f in files for row in shown_rows(f)]
        dest = out / repo
        dest.mkdir(parents=True, exist_ok=True)
        write_jsonl(
            dest / "failures.jsonl", sorted(fails, key=lambda r: r["time"])
        )
        write_jsonl(
            dest / "shown.jsonl", sorted(shown, key=lambda r: r["time"])
        )
        sub = sum(1 for r in fails if r["agent"])
        print(
            f"{repo}: {len(fails)} failures ({sub} in subagents), "
            f"{len(shown)} memory shown"
        )


def selftest() -> None:
    counter = iter(range(100))

    def rec(**kw: object) -> str:
        n = next(counter)
        base: dict = {
            "uuid": f"u{n}",
            "timestamp": f"2026-12-01T00:00:{n:02d}Z",
        }
        base.update(kw)
        return json.dumps(base)

    with tempfile.TemporaryDirectory() as tmp:
        proj = Path(tmp) / "-Users-me-Projects-demo"
        proj.mkdir()
        lines: list[str] = []
        lines.append(
            rec(
                type="attachment",
                attachment={
                    "type": "hook_success",
                    "hookName": "SessionStart:startup",
                    "content": "[context-kit] memory\nWATCH OUT: disk",
                },
            )
        )
        lines.append(
            rec(type="user", message={"role": "user", "content": "fix it"})
        )
        lines.append(
            rec(
                type="assistant",
                message={
                    "id": "m1",
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "t1",
                            "name": "Bash",
                            "input": {"command": "ls *.x"},
                        },
                        {
                            "type": "tool_use",
                            "id": "t2",
                            "name": "Read",
                            "input": {"file_path": "/r/.memories/gotchas.md"},
                        },
                    ],
                },
            )
        )
        lines.append(
            rec(
                type="user",
                message={
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "t1",
                            "is_error": True,
                            "content": "x" * 5000
                            + "zsh: no matches found: *.x",
                        },
                        {
                            "type": "tool_result",
                            "tool_use_id": "t2",
                            "content": "- **Disk** fills",
                        },
                    ],
                },
            )
        )
        lines.append(rec(type="system", subtype="compact_boundary"))
        lines.append(
            rec(
                type="user",
                toolDenialKind="automode-blocked",
                message={
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "t9",
                            "is_error": True,
                            "content": "denied",
                        }
                    ],
                },
            )
        )
        (proj / "s1.jsonl").write_text("\n".join(lines) + "\n")
        sub = proj / "s1" / "subagents"
        sub.mkdir(parents=True)
        lines = []
        lines.append(
            rec(
                type="assistant",
                isSidechain=True,
                message={
                    "id": "m2",
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "t3",
                            "name": "Bash",
                            "input": {"command": "rm x"},
                        }
                    ],
                },
            )
        )
        lines.append(
            rec(
                type="user",
                isSidechain=True,
                toolDenialKind="automode-blocked",
                message={
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "t3",
                            "is_error": True,
                            "content": "blocked by auto mode",
                        }
                    ],
                },
            )
        )
        (sub / "agent-a1.jsonl").write_text("\n".join(lines) + "\n")
        out = Path(tmp) / "out"
        run(out, [proj])
        fails = [
            json.loads(x)
            for x in (out / "demo" / "failures.jsonl").read_text().splitlines()
        ]
        shown = [
            json.loads(x)
            for x in (out / "demo" / "shown.jsonl").read_text().splitlines()
        ]
    assert [(f["agent"], f["outcome"]) for f in fails] == [
        ("", "failed"),
        ("agent", "denied"),
    ], fails
    assert "no matches found" in fails[0]["error"]
    assert [s["source"] for s in shown] == ["digest", "read", "compact"], shown
    assert "Disk" in shown[1]["text"]
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    elif len(sys.argv) >= 3:
        run(Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]])
    else:
        sys.exit(__doc__)

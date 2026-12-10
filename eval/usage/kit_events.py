#!/usr/bin/env python3
"""Extract context-kit events from raw Claude Code transcripts.

One row per session.

Usage:
    kit_events.py OUT_DIR PROJECT_DIR...
        # PROJECT_DIR = ~/.claude/projects/<slug>
    kit_events.py --selftest

Writes OUT_DIR/sessions.tsv (one row per session), OUT_DIR/commands.tsv
(one row per kit command run) and OUT_DIR/mcs_calls.tsv (one row per
memory-context.sh call), then prints a per-repo rollup. Stdlib only.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

KIT_COMMAND = re.compile(
    r"^(?:(?:context-kit|session-memory):)?(load|save|dream|setup)$"
)
COMMAND_NAME = re.compile(r"<command-name>/?([^<\s]+)</command-name>")
MCS = re.compile(r"memory-context\.sh\"?\s+(\w+)")
MEMORY_PATH = re.compile(r"\.memories\b|\.serena/memories\b")
# shortcut: heuristic for shell writes to memory, misses odd forms
# (python open(..., "w")), fine for counting
MEMORY_WRITE = re.compile(
    r"cat >|>\s*\S*\.memories/|sed -i|write_text|\btee\b"
)
SERENA_WRITES = (
    "mcp__serena__write_memory",
    "mcp__serena__edit_memory",
    "mcp__serena__delete_memory",
    "mcp__serena__rename_memory",
)
DIGEST_MARK = "[context-kit]"
EDIT_TOOLS = ("Edit", "Write", "MultiEdit")
WANTED = re.compile(r'"type":\s?"(?:user|assistant|attachment)"')


def ts(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def usage_total(u: dict) -> tuple[int, int]:
    keys = (
        "input_tokens",
        "cache_creation_input_tokens",
        "cache_read_input_tokens",
    )
    return sum(u.get(k) or 0 for k in keys), u.get("output_tokens") or 0


def records(path: Path) -> Iterator[dict]:
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not WANTED.search(line):
                continue
            try:
                yield json.loads(line)
            except ValueError:
                continue


def text_of(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            b.get("text", "")
            for b in content
            if isinstance(b, dict) and b.get("type") == "text"
        )
    return ""


def is_human_prompt(r: dict) -> bool:
    if r.get("type") != "user" or r.get("isMeta") or r.get("isSidechain"):
        return False
    c = (r.get("message") or {}).get("content")
    if isinstance(c, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in c
    ):
        return False
    t = text_of(c).lstrip()
    return bool(t) and not t.startswith(
        (
            "<system-reminder>",
            "<task-notification>",
            "<local-command",
            "[Request interrupted",
        )
    )


def subagent_runs(session_file: Path) -> list[tuple]:
    """(start, in_tokens, out_tokens, agent_type) per subagent of a session."""
    runs = []
    for f in sorted(
        session_file.with_suffix("").glob("subagents/agent-*.jsonl")
    ):
        start, tin, tout, seen = None, 0, 0, set()
        for r in records(f):
            start = start or ts(r.get("timestamp"))
            m = r.get("message") or {}
            if r.get("type") == "assistant" and m.get("id") not in seen:
                seen.add(m.get("id"))
                i, o = usage_total(m.get("usage") or {})
                tin, tout = tin + i, tout + o
        meta = f.with_suffix(".meta.json")
        kind = ""
        if meta.exists():
            try:
                kind = json.loads(meta.read_text()).get("agentType", "")
            except ValueError:
                pass
        if start:
            runs.append((start, tin, tout, kind))
    return runs


def _new_session(path: Path, repo: str) -> dict:
    return {
        "repo": repo,
        "session": path.stem,
        "start": None,
        "end": None,
        "prompts": 0,
        "in_tok": 0,
        "out_tok": 0,
        "digest_chars": 0,
        "mem_reads": 0,
        "mem_edits": 0,
    }


def _is_session_start_hook(a: object) -> bool:
    return (
        isinstance(a, dict)
        and a.get("type") == "hook_success"
        and str(a.get("hookName", "")).startswith("SessionStart")
    )


def _memory_use(name: object, inp: dict) -> str | None:
    """Which counter ("mem_edits" or "mem_reads") a tool call bumps."""
    path = str(inp.get("file_path", ""))
    if name in EDIT_TOOLS and MEMORY_PATH.search(path):
        return "mem_edits"
    if name in SERENA_WRITES:
        return "mem_edits"
    if name == "mcp__serena__read_memory":
        return "mem_reads"
    if name == "Read" and MEMORY_PATH.search(path):
        return "mem_reads"
    cmd = str(inp.get("command", ""))
    if (
        name == "Bash"
        and MEMORY_PATH.search(cmd)
        and "memory-context.sh" not in cmd
    ):
        return "mem_edits" if MEMORY_WRITE.search(cmd) else "mem_reads"
    return None


def _tool_use(
    s: dict, events: list, uses: dict, b: dict, t: datetime | None
) -> None:
    uses[b.get("id")] = b
    inp = b.get("input") or {}
    if b.get("name") == "Skill":
        name = str(inp.get("skill", "")).lstrip("/")
        if KIT_COMMAND.match(name):
            events.append((t, "command", (name, "skill")))
    key = _memory_use(b.get("name"), inp)
    if key:
        s[key] += 1


def _assistant(
    s: dict,
    events: list,
    uses: dict,
    seen: set,
    m: dict,
    t: datetime | None,
) -> None:
    if m.get("id") not in seen:
        seen.add(m.get("id"))
        i, o = usage_total(m.get("usage") or {})
        s["in_tok"] += i
        s["out_tok"] += o
        events.append((t, "usage", (i, o)))
    for b in m.get("content") or []:
        if isinstance(b, dict) and b.get("type") == "tool_use":
            _tool_use(s, events, uses, b, t)


def _user(
    s: dict,
    events: list,
    uses: dict,
    r: dict,
    m: dict,
    t: datetime | None,
) -> None:
    c = m.get("content")
    if is_human_prompt(r):
        s["prompts"] += 1
        hit = COMMAND_NAME.search(text_of(c))
        name = hit.group(1) if hit else ""
        if KIT_COMMAND.match(name):
            events.append((t, "command", (name, "slash")))
        else:
            events.append((t, "prompt", None))
    if isinstance(c, list):
        events.extend(
            (t, "result", (uses.get(b.get("tool_use_id")), b, r))
            for b in c
            if isinstance(b, dict) and b.get("type") == "tool_result"
        )


def scan_session(path: Path, repo: str) -> tuple[dict, list]:
    s = _new_session(path, repo)
    events: list = []  # (time, kind, payload) in file order
    uses: dict = {}
    seen: set = set()
    for r in records(path):
        t = ts(r.get("timestamp"))
        if t:
            s["start"] = s["start"] or t
            s["end"] = t
        a = r.get("attachment")
        if _is_session_start_hook(a):
            if DIGEST_MARK in str(a.get("content", "")):
                s["digest_chars"] = max(s["digest_chars"], len(a["content"]))
            continue
        m = r.get("message") or {}
        if r.get("type") == "assistant" and not r.get("isSidechain"):
            _assistant(s, events, uses, seen, m, t)
        elif r.get("type") == "user" and not r.get("isSidechain"):
            _user(s, events, uses, r, m, t)
    return s, events


def mcs_rows(s: dict, events: list) -> list[dict]:
    rows = []
    for t, kind, p in events:
        if kind != "result" or not p[0] or p[0].get("name") != "Bash":
            continue
        cmd = str((p[0].get("input") or {}).get("command", ""))
        hit = MCS.search(cmd)
        if not hit:
            continue
        d = p[2].get("permissionDecision") or {}
        rows.append(
            {
                "repo": s["repo"],
                "session": s["session"],
                "time": t.isoformat() if t else "",
                "mode": hit.group(1),
                "bytes": len(cmd.encode()),
                "prompted": int(d.get("source") == "user_temporary"),
                "denied": int(
                    d.get("decision") in ("reject", "cancelled")
                    or bool(p[2].get("toolDenialKind"))
                ),
                "error": int(bool(p[1].get("is_error"))),
            }
        )
    return rows


def command_rows(s: dict, events: list, subagents: list) -> list[dict]:
    """A kit command spans from its start to the next prompt or kit command."""
    rows, cur = [], None
    for t, kind, p in [*events, (s["end"], "prompt", None)]:
        if (
            kind in ("command", "prompt")
            and cur
            and not (
                kind == "command"
                and p[1] == "skill"
                and cur["source"] == "slash"
                and p[0].endswith(cur["command"])
            )
        ):
            cur["seconds"] = (
                round((cur["_last"] - cur["_t"]).total_seconds())
                if cur["_last"] and cur["_t"]
                else 0
            )
            for st, i, o, _ in subagents:
                if cur["_t"] and t and cur["_t"] <= st <= t:
                    cur["in_tok"] += i
                    cur["out_tok"] += o
                    cur["subagents"] += 1
            rows.append(cur)
            cur = None
        if kind == "command" and cur is None:
            cur = {
                "repo": s["repo"],
                "session": s["session"],
                "command": p[0].split(":")[-1],
                "plugin": p[0].split(":")[0] if ":" in p[0] else "bare",
                "source": p[1],
                "time": t.isoformat() if t else "",
                "_t": t,
                "_last": t,
                "seconds": 0,
                "in_tok": 0,
                "out_tok": 0,
                "subagents": 0,
                "mcs": 0,
                "prompted": 0,
                "denied": 0,
                "errors": 0,
            }
        elif cur and kind == "usage":
            cur["_last"] = t or cur["_last"]
            cur["in_tok"] += p[0]
            cur["out_tok"] += p[1]
        elif cur and kind == "result" and p[0]:
            cur["_last"] = t or cur["_last"]
            d = p[2].get("permissionDecision") or {}
            cur["prompted"] += d.get("source") == "user_temporary"
            cur["denied"] += d.get("decision") in (
                "reject",
                "cancelled",
            ) or bool(p[2].get("toolDenialKind"))
            cur["errors"] += bool(p[1].get("is_error"))
            cur["mcs"] += p[0].get("name") == "Bash" and bool(
                MCS.search(str((p[0].get("input") or {}).get("command", "")))
            )
    for r in rows:
        r.pop("_t")
        r.pop("_last")
    return rows


def write_tsv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("")
        return
    cols = list(rows[0])
    with open(path, "w") as fh:
        fh.write("\t".join(cols) + "\n")
        for r in rows:
            fh.write("\t".join(str(r[c]) for c in cols) + "\n")


def repo_name(project_dir: Path) -> str:
    return project_dir.name.split("-Projects-")[-1]


def run(out: Path, project_dirs: list[Path]) -> tuple[list, list, list]:
    out.mkdir(parents=True, exist_ok=True)
    sessions, commands, calls = [], [], []
    for d in project_dirs:
        for f in sorted(d.glob("*.jsonl")):
            s, events = scan_session(f, repo_name(d))
            cmds = command_rows(s, events, subagent_runs(f))
            calls += mcs_rows(s, events)
            s["kit_commands"] = ",".join(c["command"] for c in cmds) or "-"
            s["minutes"] = (
                round((s["end"] - s["start"]).total_seconds() / 60)
                if s["start"]
                else 0
            )
            s["start"] = s["start"].isoformat() if s["start"] else ""
            s["end"] = s["end"].isoformat() if s["end"] else ""
            sessions.append(s)
            commands += cmds
    write_tsv(out / "sessions.tsv", sessions)
    write_tsv(out / "commands.tsv", commands)
    write_tsv(out / "mcs_calls.tsv", calls)
    return sessions, commands, calls


def _median(cs: list[dict], k: str) -> int:
    return sorted(c[k] for c in cs)[len(cs) // 2]


def rollup(sessions: list, commands: list, calls: list) -> None:
    for repo in sorted({s["repo"] for s in sessions}):
        ss = [s for s in sessions if s["repo"] == repo]
        dg = [s["digest_chars"] for s in ss if s["digest_chars"]]
        print(
            f"\n== {repo}: {len(ss)} sessions, "
            f"{sum(s['prompts'] for s in ss)} human prompts"
        )
        print(
            f"  digest shown in {len(dg)}/{len(ss)}; chars median "
            f"{sorted(dg)[len(dg) // 2] if dg else 0}, "
            f"max {max(dg, default=0)}"
        )
        print(
            "  sessions with no kit command: "
            f"{sum(s['kit_commands'] == '-' for s in ss)}"
        )
        for name in ("load", "save", "dream", "setup"):
            cs = [
                c
                for c in commands
                if c["repo"] == repo and c["command"] == name
            ]
            if not cs:
                continue
            print(
                f"  /{name}: {len(cs)} runs "
                f"({sum(c['source'] == 'skill' for c in cs)} model-invoked); "
                f"median {_median(cs, 'seconds')}s, "
                f"{_median(cs, 'in_tok') // 1000}k in / "
                f"{_median(cs, 'out_tok') // 1000}k out; "
                f"prompts {sum(c['prompted'] for c in cs)}, "
                f"denials {sum(c['denied'] for c in cs)}, "
                f"errors {sum(c['errors'] for c in cs)}"
            )
        cl = [c for c in calls if c["repo"] == repo]
        if cl:
            print(
                f"  memory-context.sh: {len(cl)} calls, "
                f"max {max(c['bytes'] for c in cl)} bytes; "
                f"prompted {sum(c['prompted'] for c in cl)}, "
                f"denied {sum(c['denied'] for c in cl)}, "
                f"errors {sum(c['error'] for c in cl)}"
            )


def selftest() -> None:
    import tempfile

    lines = [
        {
            "type": "attachment",
            "timestamp": "2026-12-01T00:00:00Z",
            "attachment": {
                "type": "hook_success",
                "hookName": "SessionStart:startup",
                "content": "[context-kit] Project memory...",
            },
        },
        {
            "type": "user",
            "timestamp": "2026-12-01T00:00:01Z",
            "message": {
                "content": "<command-name>/context-kit:save</command-name>"
            },
        },
        {
            "type": "assistant",
            "timestamp": "2026-12-01T00:00:02Z",
            "message": {
                "id": "m1",
                "usage": {"input_tokens": 10, "output_tokens": 5},
                "content": [
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "Bash",
                        "input": {
                            "command": (
                                '"/x/scripts/memory-context.sh"'
                                " write current_state"
                            )
                        },
                    }
                ],
            },
        },
        {
            "type": "assistant",
            "timestamp": "2026-12-01T00:00:02Z",
            "message": {
                "id": "m1",
                "usage": {"input_tokens": 10, "output_tokens": 5},
                "content": [],
            },
        },
        {
            "type": "user",
            "timestamp": "2026-12-01T00:00:30Z",
            "permissionDecision": {
                "decision": "accept",
                "source": "user_temporary",
            },
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "content": "ok",
                    }
                ]
            },
        },
        {
            "type": "user",
            "timestamp": "2026-12-01T00:01:00Z",
            "message": {"content": "thanks, now fix the bug"},
        },
    ]
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "s.jsonl"
        f.write_text("\n".join(json.dumps(x) for x in lines))
        s, ev = scan_session(f, "r")
        cmds, calls = command_rows(s, ev, []), mcs_rows(s, ev)
    assert (
        s["digest_chars"] == len("[context-kit] Project memory...")
        and s["prompts"] == 2
    ), s
    assert (
        len(cmds) == 1
        and cmds[0]["command"] == "save"
        and cmds[0]["seconds"] == 29
    ), cmds
    assert (
        cmds[0]["in_tok"] == 10
        and cmds[0]["prompted"] == 1
        and cmds[0]["mcs"] == 1
    ), cmds  # usage counted once
    assert calls[0]["mode"] == "write" and calls[0]["prompted"] == 1, calls
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    else:
        rollup(*run(Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]]))

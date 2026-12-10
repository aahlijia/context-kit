#!/usr/bin/env python3
"""Write redacted per-session dossiers and a memory-write timeline.

Input is raw transcripts.

Usage:
    dossiers.py OUT_DIR PROJECT_DIR...
    dossiers.py --selftest

For each project, under OUT_DIR/<repo>/:
  sessions/<id>.txt   chronological dossier: prompts, kit commands, replies,
                      tool calls, errors and denials, memory shown to the model
  memory_writes.jsonl every write to .memories/ or Serena memory, in order
  compact.txt         all sessions: prompts and failures only
Stdlib only; reuses kit_events and dream_digest.redact.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "scripts"))

import kit_events as k  # noqa: E402
from dream_digest import redact  # noqa: E402

PROMPT_CHARS = 3000
REPLY_CHARS = 800
TOOL_CHARS = 200
ERROR_CHARS = 400
SHOWN_CHARS = 6000
WRITE_CHARS = 15000
COMPACT_PROMPT = 800
COMPACT_ERROR = 250


def cut(text: object, limit: int) -> str:
    """Redact first, then cut, so a secret is never split past the redactor."""
    t = redact(str(text))
    return t if len(t) <= limit else t[:limit] + f" [...{len(t) - limit} more]"


def stamp(r: dict) -> str:
    return str(r.get("timestamp", ""))[:19].replace("T", " ")


def target(inp: dict) -> str:
    for key in (
        "command",
        "file_path",
        "skill",
        "subagent_type",
        "pattern",
        "query",
        "url",
        "memory_file_name",
    ):
        if inp.get(key):
            return str(inp[key])
    return json.dumps(inp)[:TOOL_CHARS]


def memory_write(use: dict) -> tuple[str, str] | None:
    """(target, text written) when a tool call writes project memory."""
    name, inp = use.get("name"), use.get("input") or {}
    path = str(inp.get("file_path", ""))
    if name in k.EDIT_TOOLS and k.MEMORY_PATH.search(path):
        return path, str(
            inp.get("content")
            or inp.get("new_string")
            or inp.get("edits")
            or ""
        )
    if name in k.SERENA_WRITES:
        return str(
            inp.get("memory_file_name") or inp.get("memory_name") or name
        ), json.dumps(inp)
    cmd = str(inp.get("command", ""))
    if (
        name == "Bash"
        and k.MEMORY_PATH.search(cmd)
        and k.MEMORY_WRITE.search(cmd)
    ):
        return "bash", cmd
    mode = k.MCS.search(cmd) if name == "Bash" else None
    if mode and mode.group(1) in ("write", "append", "promote", "log", "save"):
        return "memory-context.sh " + mode.group(1), cmd
    return None


def _digest_line(r: dict) -> str | None:
    a = r.get("attachment")
    if (
        isinstance(a, dict)
        and a.get("type") == "hook_success"
        and k.DIGEST_MARK in str(a.get("content", ""))
    ):
        return (
            f"[{stamp(r)}] MEMORY SHOWN (SessionStart digest):\n"
            f"{cut(a['content'], SHOWN_CHARS)}"
        )
    return None


def _assistant_lines(
    r: dict, m: dict, path: Path, full: list, uses: dict, writes: list
) -> None:
    for b in m.get("content") or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text" and b.get("text", "").strip():
            full.append(f"[{stamp(r)}] CLAUDE: {cut(b['text'], REPLY_CHARS)}")
        elif b.get("type") == "tool_use":
            uses[b.get("id")] = b
            tool = cut(target(b.get("input") or {}), TOOL_CHARS)
            full.append(f"[{stamp(r)}] TOOL {b.get('name')}: {tool}")
            w = memory_write(b)
            if w:
                writes.append(
                    {
                        "time": r.get("timestamp"),
                        "session": path.stem,
                        "target": w[0],
                        "text": cut(w[1], WRITE_CHARS),
                    }
                )


def _prompt_lines(r: dict, c: object, full: list, compact: list) -> bool:
    """Record a human prompt; return whether it is a kit command."""
    text = k.text_of(c)
    hit = k.COMMAND_NAME.search(text)
    name = hit.group(1) if hit else ""
    in_kit = bool(k.KIT_COMMAND.match(name))
    label = f"KIT COMMAND /{name}" if in_kit else "USER"
    full.append(f"[{stamp(r)}] {label}: {cut(text, PROMPT_CHARS)}")
    compact.append(f"[{stamp(r)}] {label}: {cut(text, COMPACT_PROMPT)}")
    return in_kit


def _result_flag(r: dict, b: dict) -> str:
    d = r.get("permissionDecision") or {}
    if d.get("decision") in ("reject", "cancelled") or r.get("toolDenialKind"):
        return "DENIED"
    if b.get("is_error"):
        return "ERROR"
    return "ASKED" if d.get("source") == "user_temporary" else ""


def _result_lines(
    r: dict, b: dict, use: dict, in_kit: bool, full: list, compact: list
) -> None:
    body = (
        k.text_of(b.get("content"))
        if isinstance(b.get("content"), list)
        else str(b.get("content", ""))
    )
    flag = _result_flag(r, b)
    if flag:
        tool = cut(target(use.get("input") or {}), 150)
        line = f"[{stamp(r)}] {flag} {use.get('name')}: {tool} -> "
        full.append(line + cut(body, ERROR_CHARS))
        compact.append(line + cut(body, COMPACT_ERROR))
    elif in_kit and use.get("name") in ("Bash", "Read", "Skill"):
        full.append(
            f"[{stamp(r)}] RESULT (in kit command): {cut(body, SHOWN_CHARS)}"
        )


def session_lines(path: Path, writes: list) -> tuple[list[str], list[str]]:
    """Full dossier lines and compact lines for one session."""
    full: list[str] = []
    compact: list[str] = []
    uses: dict = {}
    in_kit = False
    for r in k.records(path):
        shown = _digest_line(r)
        if shown:
            full.append(shown)
            continue
        if r.get("isSidechain"):
            continue
        m = r.get("message") or {}
        if r.get("type") == "assistant":
            _assistant_lines(r, m, path, full, uses, writes)
            continue
        if r.get("type") != "user":
            continue
        c = m.get("content")
        if k.is_human_prompt(r):
            in_kit = _prompt_lines(r, c, full, compact)
        if isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    use = uses.get(b.get("tool_use_id")) or {}
                    _result_lines(r, b, use, in_kit, full, compact)
    return full, compact


def run(out: Path, project_dirs: list[Path]) -> None:
    for d in project_dirs:
        repo = k.repo_name(d)
        sdir = out / repo / "sessions"
        sdir.mkdir(parents=True, exist_ok=True)
        writes: list = []
        compact: list = []
        files = sorted(
            d.glob("*.jsonl"),
            key=lambda f: next(
                (
                    str(r.get("timestamp"))
                    for r in k.records(f)
                    if r.get("timestamp")
                ),
                "",
            ),
        )
        for f in files:
            full, short = session_lines(f, writes)
            (sdir / f"{f.stem}.txt").write_text(
                f"SESSION {f.stem} ({repo})\n" + "\n".join(full) + "\n"
            )
            compact.append(f"\n=== SESSION {f.stem}\n" + "\n".join(short))
        (out / repo / "compact.txt").write_text("\n".join(compact) + "\n")
        with open(out / repo / "memory_writes.jsonl", "w") as fh:
            for w in sorted(writes, key=lambda w: str(w["time"])):
                fh.write(json.dumps(w) + "\n")
        print(
            f"{repo}: {len(files)} dossiers, {len(writes)} memory writes, "
            f"compact {len(''.join(compact)) // 1000} KB"
        )


def selftest() -> None:
    import tempfile

    key = "sk_" + "live_" + "a" * 24
    lines = [
        {
            "type": "user",
            "timestamp": "2026-12-01T00:00:01Z",
            "message": {
                "content": (
                    f"<command-name>/context-kit:save</command-name> {key}"
                )
            },
        },
        {
            "type": "assistant",
            "timestamp": "2026-12-01T00:00:02Z",
            "message": {
                "id": "m",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "t",
                        "name": "Bash",
                        "input": {
                            "command": (
                                "cat > .memories/current_state.md "
                                "<<'EOF'\nstate\nEOF"
                            )
                        },
                    }
                ],
            },
        },
        {
            "type": "user",
            "timestamp": "2026-12-01T00:00:03Z",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t",
                        "is_error": True,
                        "content": "boom",
                    }
                ]
            },
        },
    ]
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "s.jsonl"
        f.write_text("\n".join(json.dumps(x) for x in lines))
        writes: list = []
        full, short = session_lines(f, writes)
    text = "\n".join(full)
    assert key not in text and "KIT COMMAND /context-kit:save" in text, text
    assert (
        "ERROR Bash" in "\n".join(short)
        and len(writes) == 1
        and writes[0]["target"] == "bash"
    ), (short, writes)
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        selftest()
    else:
        run(Path(sys.argv[1]), [Path(p) for p in sys.argv[2:]])

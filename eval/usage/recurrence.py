#!/usr/bin/env python3
"""Recurrence of recorded gotchas and decisions, from failures.py output.

Usage:
    recurrence.py items OUT_DIR REPO[=REPO_PATH]...
        # needs OUT_DIR/<repo>/memory_writes.jsonl (dossiers.py) and
        # shown.jsonl (failures.py); writes OUT_DIR/<repo>/items.jsonl
    recurrence.py score OUT_DIR MATCHES.jsonl...
        # MATCHES rows: repo, key, match (literal text, "" = none);
        # prints one JSON row per item: recurred | stuck | can't tell,
        # and per recurrence whether the item was shown first
    recurrence.py sheet OUT_DIR REPO=REPO_PATH...
        # blind coding sheet of current gotchas on stdout
    recurrence.py agree SCORE_A.jsonl SCORE_B.jsonl
        # Cohen's kappa between two coders' verdicts
    recurrence.py --selftest

An item is a gotcha bullet (`- **Title**` or a plain `- ` bullet in
gotchas*.md) or a decision heading (`### YYYY-MM-DD: Title`). Its
first-seen time is the earliest memory write or shown memory text that
holds it. Stdlib only.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BOLD = re.compile(r"^- \*\*(.+?)\*\*")
PLAIN = re.compile(r"^- (?!\*\*)(\S.{20,})")
DECISION = re.compile(r"^#{2,3} (\d{4}-\d\d-\d\d):? (.+)")
GOTCHA_HINT = re.compile(r"gotcha|watch out", re.I)
GOTCHA_FILE = re.compile(r"\.memories/gotchas|(?:write|append) gotchas")
KEY_CHARS = 50
TEXT_CHARS = 600
QUIET_DAYS = 2  # a stuck item needs this many days of sessions after it


def flat(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def key_of(title: str) -> str:
    return flat(title)[:KEY_CHARS].strip()


def items_in(text: str, gotcha_context: bool) -> list[tuple[str, str, str]]:
    """(kind, key, line) for each item a memory text holds."""
    found = []
    for line in text.splitlines():
        line = line.strip()
        d = DECISION.match(line)
        if d:
            found.append(("decision", key_of(d.group(2)), line))
            continue
        b = BOLD.match(line)
        if b and gotcha_context:
            found.append(("gotcha", key_of(b.group(1)), line))
            continue
        p = PLAIN.match(line)
        if p and gotcha_context and len(line) > 60:
            found.append(("gotcha", key_of(p.group(1)), line))
    return found


def _sections(text: str) -> list[tuple[bool, str]]:
    """Split shown memory into (is gotcha section, text) parts."""
    parts, cur, flag = [], [], False
    for line in text.splitlines():
        if line.startswith("#") or line.isupper() or line.endswith(":"):
            parts.append((flag, "\n".join(cur)))
            cur, flag = [], bool(GOTCHA_HINT.search(line))
        cur.append(line)
    parts.append((flag, "\n".join(cur)))
    return parts


def _sources(out: Path, repo: str) -> list[tuple[str, str, str, str]]:
    """(time, session, where, text) of every memory write and showing."""
    rows = []
    for name in ("memory_writes.jsonl", "shown.jsonl"):
        f = out / repo / name
        if not f.exists():
            continue
        for line in f.read_text(encoding="utf-8").split("\n"):
            if not line:
                continue
            r = json.loads(line)
            where = r.get("target") or r.get("source") or ""
            rows.append((r["time"], r["session"], where, r["text"]))
    return sorted(rows)


def _git_versions(path: Path, name: str) -> list[str]:
    """Every committed version of the memory files (read-only git)."""
    import subprocess

    try:
        log = subprocess.run(
            [
                "git",
                "-C",
                str(path),
                "log",
                "-p",
                "--format=%n",
                "--",
                f".memories/{name}",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [line[1:] for line in log.splitlines() if line.startswith("+")]


def _file_texts(path: Path) -> list[tuple[bool, str]]:
    """(is gotchas, text) of the memory files and their git history."""
    texts = []
    for f in sorted((path / ".memories").glob("*.md")):
        if f.name.startswith(("gotchas", "decisions")):
            gotcha = f.name.startswith("gotchas")
            texts.append((gotcha, f.read_text(encoding="utf-8")))
    for name in ("gotchas.md", "decisions.md"):
        lines = _git_versions(path, name)
        texts.append((name == "gotchas.md", "\n".join(lines)))
    return texts


def _write_texts(out: Path, repo: str) -> list[tuple[bool, str]]:
    """(is gotchas, text) of session writes aimed at the memory files."""
    texts = []
    for _, _, where, text in _sources(out, repo):
        if "/" in where or where.startswith("memory-context"):
            hit = "gotchas" in where or bool(GOTCHA_FILE.search(text[:300]))
            if hit or "decisions" in where or "decisions" in text[:300]:
                texts.append((hit, text))
    return texts


def _canonical(out: Path, repo: str, path: Path | None) -> dict[str, tuple]:
    """key -> (kind, line) for items that were ever in a memory file."""
    texts = (_file_texts(path) if path else []) + _write_texts(out, repo)
    found: dict[str, tuple] = {}
    for gotcha, text in texts:
        for kind, key, line in items_in(text, gotcha):
            if len(key) >= 8:
                found.setdefault(key, (kind, line))
    return found


def build_items(out: Path, repo: str, path: Path | None) -> list[dict]:
    canon = _canonical(out, repo, path)
    sources = [(t, sid, flat(text)) for t, sid, _, text in _sources(out, repo)]
    rows = []
    for key, (kind, line) in canon.items():
        seen = next(
            ((t, sid) for t, sid, flat in sources if key in flat), None
        )
        rows.append(
            {
                "repo": repo,
                "key": key,
                "kind": kind,
                "first_seen": seen[0] if seen else "",
                "first_session": seen[1] if seen else "",
                "text": line[:TEXT_CHARS],
            }
        )
    return sorted(rows, key=lambda i: i["first_seen"] or "9999")


def cmd_items(out: Path, repos: list[str]) -> None:
    for arg in repos:
        repo, _, where = arg.partition("=")
        rows = build_items(out, repo, Path(where) if where else None)
        with (out / repo / "items.jsonl").open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        g = sum(1 for r in rows if r["kind"] == "gotcha")
        undated = sum(1 for r in rows if not r["first_seen"])
        print(
            f"{repo}: {g} gotchas, {len(rows) - g} decisions, "
            f"{undated} never seen in a session"
        )


def _jsonl(path: Path) -> list[dict]:
    return [
        json.loads(x)
        for x in path.read_text(encoding="utf-8").split("\n")
        if x
    ]


def was_shown(shown: list[dict], session: str, before: str, key: str) -> str:
    """'in context' | 'before compaction' | 'not shown' for one failure."""
    state = "not shown"
    for s in shown:
        if s["session"] != session or s["time"] >= before:
            continue
        if s["source"] == "compact":
            state = "before compaction" if state != "not shown" else state
        elif key in flat(s["text"]):
            state = "in context"
    return state


def score_item(
    item: dict, match: str, fails: list[dict], shown: list[dict], end: str
) -> dict:
    row = {"repo": item["repo"], "key": item["key"], "match": match}
    if not match:
        return {**row, "verdict": "can't tell", "why": "no literal match"}
    if not item["first_seen"]:
        return {**row, "verdict": "can't tell", "why": "undated"}
    hit = [f for f in fails if match in f["error"] or match in f["target"]]
    before = [f for f in hit if f["time"] < item["first_seen"]]
    after = [f for f in hit if f["time"] >= item["first_seen"]]
    row["before"] = len(before)
    row["after_sessions"] = sorted({f["session"][:8] for f in after})
    if after:
        row["verdict"] = "recurred"
        row["first_recurrence"] = after[0]["time"]
        row["recurrences"] = [
            {
                "time": f["time"],
                "session": f["session"][:8],
                "agent": f["agent"],
                "shown": "subagent"
                if f["agent"]
                else was_shown(shown, f["session"], f["time"], item["key"]),
            }
            for f in after
        ]
        return row
    quiet = _days(item["first_seen"], end) >= QUIET_DAYS
    row["verdict"] = "stuck" if before and quiet else "can't tell"
    if row["verdict"] == "can't tell":
        row["why"] = "never failed before" if not before else "too recent"
    return row


def _days(a: str, b: str) -> float:
    from datetime import datetime

    def p(x: str) -> datetime:
        return datetime.fromisoformat(x.replace("Z", "+00:00"))

    return (p(b) - p(a)).total_seconds() / 86400


def cmd_sheet(out: Path, repos: list[str]) -> None:
    """Print a blind coding sheet of current gotchas; keep the id map."""
    full = []
    for arg in repos:
        repo, _, where = arg.partition("=")
        for f in sorted((Path(where) / ".memories").glob("gotchas*.md")):
            for kind, key, line in items_in(
                f.read_text(encoding="utf-8"), True
            ):
                if kind == "gotcha" and len(key) >= 8:
                    full.append(
                        {
                            "id": f"G{len(full):04d}",
                            "repo": repo,
                            "key": key,
                            "text": line[:TEXT_CHARS],
                        }
                    )
    (out / "coding").mkdir(parents=True, exist_ok=True)
    (out / "coding" / "items_full.json").write_text(json.dumps(full))
    for r in full:
        print(
            json.dumps(
                {"id": r["id"], "gotcha": r["text"]}, ensure_ascii=False
            )
        )


def _with_keys(out: Path, rows: list[dict]) -> list[dict]:
    """Coder rows carry only an id: add repo and key from the sheet map."""
    if all("key" in r for r in rows):
        return rows
    ids = {
        r["id"]: r
        for r in json.loads((out / "coding" / "items_full.json").read_text())
    }
    return [{**ids[r["id"]], **r} for r in rows]


def cmd_agree(a: Path, b: Path) -> None:
    sa = {(r["repo"], r["key"]): r["verdict"] for r in _jsonl(a)}
    sb = {(r["repo"], r["key"]): r["verdict"] for r in _jsonl(b)}
    keys = sorted(set(sa) & set(sb))
    va, vb = [sa[k] for k in keys], [sb[k] for k in keys]
    same = sum(x == y for x, y in zip(va, vb))
    print(f"items {len(keys)}, agree {same}, kappa {kappa(va, vb):.3f}")


def cmd_score(out: Path, match_files: list[Path]) -> None:
    matches = {
        (m["repo"], m["key"]): m.get("match", "")
        for f in match_files
        for m in _with_keys(out, _jsonl(f))
    }
    for repo in sorted({r for r, _ in matches}):
        d = out / repo
        fails = _jsonl(d / "failures.jsonl")
        shown = _jsonl(d / "shown.jsonl")
        end = max((f["time"] for f in fails), default="9999")
        for item in _jsonl(d / "items.jsonl"):
            if (repo, item["key"]) in matches:
                m = matches[(repo, item["key"])]
                print(json.dumps(score_item(item, m, fails, shown, end)))


def kappa(a: list[str], b: list[str]) -> float:
    """Cohen's kappa for two coders' labels of the same items."""
    n = len(a)
    seen = 0.0
    for c in set(a) | set(b):
        seen += (a.count(c) / n) * (b.count(c) / n)
    agree = sum(x == y for x, y in zip(a, b)) / n
    return 1.0 if seen == 1 else (agree - seen) / (1 - seen)


def selftest() -> None:
    assert kappa(list("aabb"), list("aabb")) == 1.0
    assert abs(kappa(list("aabb"), list("abab"))) < 1e-9
    assert round(kappa(list("aaab"), list("aabb")), 3) == 0.5
    text = (
        "# Gotchas\n- **Disk fills from scratch maps.** Clean them.\n"
        "### 2026-12-01: Keep gotchas tracked\n"
    )
    got = items_in(text, True)
    assert [g[0] for g in got] == ["gotcha", "decision"], got
    assert got[0][1] == "disk fills from scratch maps"
    item = {"repo": "r", "key": "disk fills", "first_seen": "2026-12-02T00"}
    fails = [
        {
            "time": "2026-12-01T00",
            "session": "s0",
            "agent": "",
            "error": "No space left on device",
            "target": "",
        },
        {
            "time": "2026-12-05T00",
            "session": "s1",
            "agent": "",
            "error": "No space left on device",
            "target": "",
        },
    ]
    shown = [
        {
            "time": "2026-12-05T00:00",
            "session": "s1",
            "source": "digest",
            "text": "",
        },
        {
            "time": "2026-12-04T23",
            "session": "s1",
            "source": "load",
            "text": "- **Disk fills** x",
        },
    ]
    r = score_item(item, "No space left", fails, shown, "2026-12-09T00")
    assert r["verdict"] == "recurred" and r["before"] == 1, r
    assert r["recurrences"][0]["shown"] == "in context", r
    r = score_item(item, "No space left", fails[:1], [], "2026-12-09T00:00")
    assert r["verdict"] == "stuck", r
    r = score_item(item, "", fails, [], "2026-12-09T00:00")
    assert r["verdict"] == "can't tell"
    print("selftest ok")


def main(argv: list[str]) -> None:
    if argv == ["--selftest"]:
        selftest()
    elif len(argv) >= 3 and argv[0] == "items":
        cmd_items(Path(argv[1]), argv[2:])
    elif len(argv) >= 3 and argv[0] == "sheet":
        cmd_sheet(Path(argv[1]), argv[2:])
    elif len(argv) == 3 and argv[0] == "agree":
        cmd_agree(Path(argv[1]), Path(argv[2]))
    elif len(argv) >= 3 and argv[0] == "score":
        cmd_score(Path(argv[1]), [Path(p) for p in argv[2:]])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])

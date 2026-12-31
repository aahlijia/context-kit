#!/usr/bin/env python3
"""Before/after table across context-kit releases, from the extractors' output.

Usage:
    periods.py OUT_DIR [--exclude REPO]... [--cutoff ISO]
    periods.py --selftest

Reads OUT_DIR/sessions.tsv and commands.tsv (kit_events.py) and
OUT_DIR/<repo>/failures.jsonl and shown.jsonl (failures.py). Prints one
row per period: sessions, digest injections and characters per session,
saves, gaps between saves, long sessions with no save, failures per
session (main thread and subagents). Counts, not rates: a period can be
a few days long. Stdlib only.
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

# Tag times in UTC; P3 starts when the short digest first reached a session.
# Add a row when a fix ships, or the re-measure targets cannot be read.
PERIODS = (
    ("session-memory", "2000-01-01T00:00:00Z"),
    ("ck 0.1.0-0.1.2", "2026-12-05T00:00:00Z"),
    ("ck 0.1.3", "2026-12-07T16:35:03Z"),
    ("ck 0.1.4-0.1.5", "2026-12-10T02:16:55Z"),
    # First subagent that got the gotcha titles.
    ("ck 0.1.6-0.1.7", "2026-12-14T14:19:07Z"),
    # First save brief with fold evidence.
    ("ck 0.1.8", "2026-12-16T11:48:51Z"),
    # Only /dream changed, so this is the 0.1.9 tag time.
    ("ck 0.1.9-0.1.11", "2026-12-22T12:32:33Z"),
    # First subagent that got up to 3,000 bytes of titles.
    ("ck 0.1.12-0.1.15", "2026-12-28T11:43:52Z"),
)
LONG_HOURS = 6
CHARS_PER_TOKEN = 4


def when(x: str) -> datetime:
    t = datetime.fromisoformat(x.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def period_of(x: str) -> str:
    name = PERIODS[0][0]
    for label, start in PERIODS:
        if when(x) >= when(start):
            name = label
    return name


def _tsv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8")
    return [json.loads(x) for x in text.split("\n") if x]


def save_gaps(saves: list[dict]) -> list[float]:
    """Days between consecutive saves, within each repo."""
    gaps, by_repo = [], {}
    for s in saves:
        by_repo.setdefault(s["repo"], []).append(when(s["time"]))
    for times in by_repo.values():
        times.sort()
        gaps += [
            (b - a).total_seconds() / 86400 for a, b in zip(times, times[1:])
        ]
    return gaps


def table(out: Path, exclude: set[str], cutoff: str) -> list[dict]:
    sessions = [
        s
        for s in _tsv(out / "sessions.tsv")
        if s["repo"] not in exclude and s["start"] and s["start"] < cutoff
    ]
    saves = [
        c
        for c in _tsv(out / "commands.tsv")
        if c["command"].endswith("save") and c["repo"] not in exclude
    ]
    saved = {c["session"] for c in saves}
    fails: dict[str, list] = {}
    digests: dict[str, list] = {}
    for repo in {s["repo"] for s in sessions}:
        for f in _jsonl(out / repo / "failures.jsonl"):
            fails.setdefault(f["session"], []).append(f)
        for d in _jsonl(out / repo / "shown.jsonl"):
            if d["source"] == "digest":
                digests.setdefault(d["session"], []).append(len(d["text"]))
    rows = []
    for label, _ in PERIODS:
        ss = [s for s in sessions if period_of(s["start"]) == label]
        ids = {s["session"] for s in ss}
        long = [s for s in ss if int(s["minutes"] or 0) >= LONG_HOURS * 60]
        dg = [c for i in ids for c in digests.get(i, [])]
        fl = [f for i in ids for f in fails.get(i, [])]
        ps = [c for c in saves if period_of(c["time"]) == label]
        gaps = save_gaps(ps)
        n = len(ss) or 1
        rows.append(
            {
                "period": label,
                "sessions": len(ss),
                "digests_per_session": round(len(dg) / n, 1),
                "digest_tokens_per_session": round(
                    sum(dg) / CHARS_PER_TOKEN / n
                ),
                "saves": len(ps),
                "median_gap_days": round(median(gaps), 2) if gaps else None,
                "max_gap_days": round(max(gaps), 1) if gaps else None,
                "long_sessions": len(long),
                "long_without_save": sum(
                    1 for s in long if s["session"] not in saved
                ),
                "fails_main_per_session": round(
                    sum(1 for f in fl if not f["agent"]) / n, 1
                ),
                "fails_sub_per_session": round(
                    sum(1 for f in fl if f["agent"]) / n, 1
                ),
            }
        )
    return rows


def selftest() -> None:
    assert period_of("2026-12-04T23:59:59Z") == "session-memory"
    assert period_of("2026-12-08T00:00:00+00:00") == "ck 0.1.3"
    assert period_of("2026-12-11T00:00:00Z") == "ck 0.1.4-0.1.5"
    assert period_of("2026-12-15T00:00:00Z") == "ck 0.1.6-0.1.7"
    assert period_of("2026-12-23T00:00:00Z") == "ck 0.1.9-0.1.11"
    assert period_of("2026-12-29T00:00:00Z") == "ck 0.1.12-0.1.15"
    saves = [
        {"repo": "a", "time": "2026-12-01T00:00:00Z"},
        {"repo": "b", "time": "2026-12-02T00:00:00Z"},
        {"repo": "a", "time": "2026-12-03T00:00:00Z"},
    ]
    assert save_gaps(saves) == [2.0], save_gaps(saves)
    print("selftest ok")


def main(argv: list[str]) -> None:
    if argv == ["--selftest"]:
        selftest()
        return
    if not argv:
        sys.exit(__doc__)
    exclude = {argv[i + 1] for i, a in enumerate(argv) if a == "--exclude"}
    cutoff = next(
        (argv[i + 1] for i, a in enumerate(argv) if a == "--cutoff"), "9999"
    )
    rows = table(Path(argv[0]), exclude, cutoff)
    cols = list(rows[0])
    print("\t".join(cols))
    for r in rows:
        print("\t".join(str(r[c]) for c in cols))


if __name__ == "__main__":
    main(sys.argv[1:])

#!/usr/bin/env python3
"""Mine repeated tool-call sequences that no skill covers, and test /dream.

Usage:
    skill_gaps.py run OUT_DIR CUTOFF_ISO KEY=REPO_PATH...
        # KEY = transcript folder name after "-Projects-"
    skill_gaps.py --selftest

The rules are frozen in OUT_DIR/rules.md (written before the first run).
For each repo, under OUT_DIR/<key>/:
  candidates.tsv  n-grams seen outside skill spans in 3+ pre-cutoff
                  sessions, with post-cutoff counts, static coverage and
                  whether the steps show in /dream's digests
  skills.tsv      per repo skill: born, signature, post-birth sessions
                  that invoked it and that ran its signature by hand
  digests/        /dream digests of the pre-cutoff records only, and
                  index.txt with the analyst batches
Stdlib only; reuses dream_digest's reader and digest writer.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))

import dream_digest as dd  # noqa: E402

MIN_SESSIONS = 3
LENGTHS = (3, 4, 5)
SIGNATURE_SIZE = 3
SUBCOMMANDS = {
    "git", "gh", "uv", "npm", "pnpm", "cargo", "go", "unity", "dekko",
    "claude", "docker", "make", "brew", "pip",
}  # fmt: skip
SCRIPT_RUNNERS = {"python", "python3", "bash", "sh"}
GENERIC_TOOLS = {
    "Read", "Edit", "Write", "MultiEdit", "NotebookEdit", "Grep", "Glob",
    "LS", "TodoWrite", "ToolSearch", "TaskOutput", "SubagentHandback",
}  # fmt: skip
GENERIC_SHELL = set(
    "ls cat head tail grep rg sed awk find echo wc sort printf pwd cd mkdir"
    " diff jq true sleep test which tr cut xargs".split()
)
BUILTINS = set(
    "clear compact model exit resume help config context cost mcp plugin"
    " login logout status permissions agents hooks memory fast effort ide"
    " rewind export add-dir usage doctor statusline theme vim upgrade bug"
    " feedback release-notes output-style plan tasks btw".split()
)
KEYWORDS = set(
    "for while if then do done source . set export exit return local"
    " read".split()
)
ASSIGNMENT = re.compile(r"^\w+=")
SUBSHELL_VALUE = re.compile(r"^\w+=[\"'$(]")
SPLIT = re.compile(r"\s*(?:&&|\|\||;|\||\n)\s*")


def program_words(command: str) -> list[str]:
    """The words of the first chain segment that runs a program."""
    text = dd.CD_PREFIX.sub("", command.strip())
    for segment in SPLIT.split(text):
        words = segment.split()
        if not words or SUBSHELL_VALUE.match(words[0]):
            continue
        while words and ASSIGNMENT.match(words[0]):
            words = words[1:]
        if words:
            return [words[0].lstrip("$(").strip("\"'"), *words[1:]]

    return []


def bash_token(command: str) -> str:
    """The program, and its subcommand or script, a shell call ran."""
    words = program_words(command)
    if not words:
        return ""

    prog = words[0].rsplit("/", 1)[-1]
    if prog in KEYWORDS or prog.startswith("-"):
        return ""

    if prog == "git" and words[1:2] == ["-C"]:
        words = [prog, *words[3:]]
    rest = [w for w in words[1:] if not w.startswith("-")]
    if prog == "npx" or (prog == "uv" and rest[:1] == ["run"]):
        tail = rest[1:] if prog == "uv" else rest
        nxt = tail[0].rsplit("/", 1)[-1] if tail else ""
        return f"{prog} run {nxt}".strip() if prog == "uv" else f"npx {nxt}"

    if prog in SUBCOMMANDS and rest:
        return f"{prog} {rest[0]}"

    if prog in SCRIPT_RUNNERS and rest:
        return f"{prog} {rest[0].rsplit('/', 1)[-1]}"

    return "" if prog in GENERIC_SHELL else prog


def token(tool: str, tool_input: object) -> str:
    """One tool call as a sequence token, or "" when it is generic."""
    if tool in GENERIC_TOOLS:
        return ""

    if tool == dd.SHELL_TOOL:
        return bash_token(dd.target(tool_input))

    if tool == dd.SKILL_TOOL:
        return f"Skill:{dd.target(tool_input)}"

    if tool in dd.AGENT_TOOLS and isinstance(tool_input, dict):
        return f"Agent:{tool_input.get('subagent_type') or 'general'}"

    if tool.startswith("mcp__"):
        parts = tool.split("__")
        return "mcp:" + ":".join(parts[1:3])

    return tool


# --- Reading a session ------------------------------------------------


@dataclass
class Session:
    sid: str
    streams: list[list[tuple[str, str]]] = field(default_factory=list)
    spans: list[tuple[str, str, str]] = field(default_factory=list)
    invoked: list[tuple[str, str]] = field(default_factory=list)


def command_skill(text: str) -> str:
    """The skill a slash command started, or "" for a built-in."""
    name = dd.COMMAND_NAME.search(text)
    if not name or name.group(1) in BUILTINS:
        return ""

    skill = name.group(1)
    args = dd.COMMAND_ARGS.search(text)
    nested = re.match(r"\s*/(\S+)", args.group(1)) if args else None
    return nested.group(1) if skill == "loop" and nested else skill


def read_main(records: list[dict], session: Session) -> None:
    """Fill the main stream, the skill spans and the invocations."""
    stream: list[tuple[str, str]] = []
    opened: list[tuple[str, str]] = []
    for record in records:
        when = record[dd.TIMESTAMP]
        if record[dd.TYPE] == "assistant":
            for block in dd.blocks(record, "tool_use"):
                name, raw = str(block.get("name")), block.get("input")
                if name == dd.SKILL_TOOL:
                    skill = dd.target(raw)
                    opened.append((when, skill))
                    session.invoked.append((when, skill))
                stream.append((when, token(name, raw)))
            continue

        if record[dd.TYPE] != "user" or dd.blocks(record, "tool_result"):
            continue

        text = dd.text_of(record[dd.MESSAGE].get(dd.CONTENT)).strip()
        skill = command_skill(text) if text.startswith("<command-") else ""
        if skill:
            opened.append((when, skill))
            session.invoked.append((when, skill))
        elif dd.is_human(record, text):
            session.spans += [(s, when, n) for s, n in opened]
            opened = []

    session.spans += [(s, dd.FOREVER, n) for s, n in opened]
    session.streams.append(stream)


def load(path: Path) -> Session:
    """One session: main thread and subagents, without /dream turns."""
    stats = dd.Stats()
    records, dreams = dd.outside_dreams(dd.read_records(path, stats))
    session = Session(path.stem)
    read_main(records, session)
    for _, sub in dd.subagent_files(path):
        stream = []
        for record in dd.read_records(sub, stats):
            when = record[dd.TIMESTAMP]
            if record[dd.TYPE] != "assistant":
                continue
            if any(a <= when < b for a, b in dreams):
                continue
            stream += [
                (when, token(str(b.get("name")), b.get("input")))
                for b in dd.blocks(record, "tool_use")
            ]
        session.streams.append(stream)

    return session


# --- Sequences --------------------------------------------------------


def collapsed(stream: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Specific tokens only, with runs of the same token merged."""
    out: list[tuple[str, str]] = []
    for when, tok in stream:
        if tok and (not out or out[-1][1] != tok):
            out.append((when, tok))

    return out


def grams(session: Session) -> list[tuple[tuple[str, ...], str, str]]:
    """Every n-gram as (tokens, start time, covering skill or "")."""
    found = []
    for stream in session.streams:
        steps = collapsed(stream)
        for n in LENGTHS:
            for i in range(len(steps) - n + 1):
                toks = tuple(t for _, t in steps[i : i + n])
                if len(set(toks)) < 2:
                    continue
                when = steps[i][0]
                found.append((toks, when, covering(session, when)))

    return found


def covering(session: Session, when: str) -> str:
    return next((n for a, b, n in session.spans if a <= when < b), "")


def contains(big: tuple[str, ...], small: tuple[str, ...]) -> bool:
    n = len(small)
    return any(big[i : i + n] == small for i in range(len(big) - n + 1))


def maximal(counts: dict[tuple, set[str]]) -> list[tuple]:
    """N-grams no longer n-gram contains with as many sessions."""
    keep = []
    for gram, sids in counts.items():
        longer = (
            g
            for g, s in counts.items()
            if len(g) > len(gram) and len(s) >= len(sids)
        )
        if not any(contains(g, gram) for g in longer):
            keep.append(gram)

    return sorted(keep, key=lambda g: (-len(counts[g]), g))


def tally(sessions: list[Session], cutoff: str) -> dict[tuple, dict]:
    """Per n-gram: uncovered pre and post sessions, covered sessions."""
    table: dict[tuple, dict] = defaultdict(lambda: defaultdict(set))
    for s in sessions:
        for toks, when, skill in grams(s):
            side = "pre" if when < cutoff else "post"
            kind = f"{side}_covered" if skill else side
            table[toks][kind].add(s.sid)

    return table


# --- Static coverage --------------------------------------------------


def born(path: Path) -> str:
    st = path.stat()
    stamp = getattr(st, "st_birthtime", st.st_mtime)
    utc = datetime.fromtimestamp(stamp, timezone.utc)
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def skill_files(repo: Path) -> dict[str, Path]:
    return {p.parent.name: p for p in repo.glob(".claude/skills/*/SKILL.md")}


def homes(repo: Path, cutoff: str) -> dict[str, str]:
    """Text of each instruction home that existed before the cutoff."""
    found = {f"skill:{n}": p for n, p in skill_files(repo).items()}
    for name in ("CLAUDE.md", ".claude/CLAUDE.md", ".claude/settings.json"):
        found[name] = repo / name

    return {
        name: path.read_text(errors="replace").lower()
        for name, path in found.items()
        if path.is_file() and born(path) < cutoff
    }


def needle(tok: str) -> str:
    return tok.split(":")[-1].lower()


def covered_by(gram: tuple[str, ...], texts: dict[str, str]) -> str:
    """The homes whose text names every step of the n-gram."""
    hits = [
        name
        for name, text in texts.items()
        if all(needle(t) in text for t in gram)
    ]
    return ",".join(sorted(hits))


# --- /dream's digests -------------------------------------------------


def bounded(cutoff: str) -> None:
    """Make dream_digest read only records before the cutoff."""
    original = dd.in_scope

    def in_scope(records: list[dict], since: str, seen: set[str]) -> list:
        early = [r for r in records if r[dd.TIMESTAMP] < cutoff]
        return original(early, since, seen)

    dd.in_scope = in_scope


def write_digests(files: list[Path], repo: Path, out: Path) -> dict[str, str]:
    """Digests as /dream writes them, from the bounded records."""
    out.mkdir(parents=True, exist_ok=True)
    # mtime order, as collect sorts, among sessions with pre-cutoff records
    files.sort(key=lambda f: (f.stat().st_mtime, f.name))
    files, _ = dd.select(files, "", 40, {})
    loaded, _ = dd.load_all(files, "", {}, dd.Stats())
    sessions = [s for s in loaded if s.active]
    texts, paths = {}, []
    for session, name in zip(sessions, dd.short_ids(sessions)):
        text = dd.digest(session, str(repo), name)
        paths.append(out / f"{name}.md")
        paths[-1].write_text(text, encoding="utf-8", errors="replace")
        texts[session.sid] = text

    index = [f"SESSIONS: {len(sessions)}", "BATCHES:", *dd.batches(paths)]
    (out / "index.txt").write_text("\n".join(index) + "\n", encoding="utf-8")
    return texts


def visible(gram: tuple[str, ...], sids: set[str], texts: dict) -> str:
    """In how many of the sessions every step shows in the digest."""
    seen = [s for s in sids if s in texts]
    shown = sum(all(needle(t) in texts[s].lower() for t in gram) for s in seen)
    return f"{shown}/{len(seen)}"


# --- Skills firing ----------------------------------------------------


def signature(sessions: list[Session], skill: str) -> list[tuple]:
    """The skill's top 3-grams by sessions, inside its own spans."""
    by: dict[tuple, set] = defaultdict(set)
    for s in sessions:
        for toks, _, name in grams(s):
            if len(toks) == 3 and name == skill:
                by[toks].add(s.sid)

    ranked = sorted(by, key=lambda g: (-len(by[g]), g))
    return ranked[:SIGNATURE_SIZE]


def firing(sessions: list[Session], skill: str, since: str) -> tuple:
    """Sessions after since that invoked the skill, and by-hand ones."""
    sig = signature(sessions, skill)
    fired, by_hand = set(), set()
    for s in sessions:
        if any(w >= since and n == skill for w, n in s.invoked):
            fired.add(s.sid)
            continue
        if any(t in sig and w >= since and not n for t, w, n in grams(s)):
            by_hand.add(s.sid)

    return sig, fired, by_hand


# --- Output -----------------------------------------------------------


def candidate_rows(table: dict, texts: dict, digests: dict) -> list[str]:
    counts = {
        g: v["pre"] for g, v in table.items() if len(v["pre"]) >= MIN_SESSIONS
    }
    rows = []
    for gram in maximal(counts):
        v = table[gram]
        rows.append(
            "\t".join(
                [
                    " > ".join(gram),
                    str(len(v["pre"])),
                    str(len(v["post"])),
                    str(len(v["pre_covered"] | v["post_covered"])),
                    covered_by(gram, texts) or "-",
                    visible(gram, v["pre"], digests),
                    ",".join(sorted(x[:8] for x in v["pre"])[:6]),
                ]
            )
        )
    return rows


def skill_rows(sessions: list[Session], repo: Path) -> list[str]:
    rows = []
    for name, path in sorted(skill_files(repo).items()):
        since = born(path)
        sig, fired, hand = firing(sessions, name, since)
        rows.append(
            "\t".join(
                [
                    name,
                    since,
                    " | ".join(" > ".join(g) for g in sig) or "-",
                    str(len(fired)),
                    str(len(hand)),
                    ",".join(sorted(x[:8] for x in hand)[:6]),
                ]
            )
        )
    return rows


CANDIDATE_HEAD = "sequence\tpre\tpost\tin_skill\thomes\tin_digest\tpre_ids"
SKILL_HEAD = "skill\tborn\tsignature\tfired\tby_hand\tby_hand_ids"


def started(session: Session, cutoff: str) -> bool:
    return any(w < cutoff for st in session.streams for w, _ in st)


def run_repo(out: Path, cutoff: str, key: str, repo: Path) -> None:
    folder = Path.home() / ".claude" / "projects"
    folder = folder / f"-Users-{Path.home().name}-Projects-{key}"
    sessions = [load(p) for p in sorted(folder.glob("*.jsonl"))]
    here = out / key
    early = [folder / f"{s.sid}.jsonl" for s in sessions if started(s, cutoff)]
    digests = write_digests(early, repo, here / "digests")
    table = tally(sessions, cutoff)
    rows = candidate_rows(table, homes(repo, cutoff), digests)
    (here / "candidates.tsv").write_text(
        "\n".join([CANDIDATE_HEAD, *rows]) + "\n", encoding="utf-8"
    )
    (here / "skills.tsv").write_text(
        "\n".join([SKILL_HEAD, *skill_rows(sessions, repo)]) + "\n",
        encoding="utf-8",
    )
    print(f"{key}: {len(sessions)} sessions, {len(rows)} candidates")


def main(argv: list[str]) -> None:
    if argv[:1] == ["--selftest"]:
        selftest()
        return

    _run, out, cutoff, *pairs = argv
    bounded(cutoff)
    for pair in pairs:
        key, _, path = pair.partition("=")
        run_repo(Path(out), cutoff, key, Path(path))


# --- Self-test --------------------------------------------------------


def selftest() -> None:
    assert bash_token("cd /x && git commit -m hi") == "git commit"
    assert bash_token("FOO=1 uv run pytest -q") == "uv run pytest"
    assert bash_token("python3 eval/usage/kit_events.py a") == (
        "python3 kit_events.py"
    )
    assert bash_token("ls -la | wc -l") == ""
    assert bash_token("T=$(date +%H:%M); git -C /r rev-parse HEAD") == (
        "git rev-parse"
    )
    assert bash_token("S=/tmp/x; for f in a; do echo; done") == ""
    assert bash_token('"$S/run.sh" --fast') == "run.sh"
    assert command_skill(
        "<command-name>/loop</command-name><command-args>/overnight fast"
        "</command-args>"
    ) == ("overnight")
    assert command_skill("<command-name>/clear</command-name>") == ""

    n = iter(range(1000))

    def rec(kind: str, content: object, minute: int) -> str:
        return json.dumps(
            {
                "type": kind,
                "uuid": f"u{next(n)}",
                "timestamp": f"2026-12-0{1 + minute // 60}T00:"
                f"{minute % 60:02d}:00Z",
                "message": {"role": kind, "content": content},
            }
        )

    def bash(cmd: str, minute: int) -> str:
        use = {"type": "tool_use", "id": f"t{minute}", "name": "Bash"}
        return rec("assistant", [{**use, "input": {"command": cmd}}], minute)

    def prompt(text: str, minute: int) -> str:
        return rec("user", text, minute)

    proc = ["git status", "uv run pytest", "git commit -m x"]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for i in range(4):
            lines = [prompt("do it", 0)]
            lines += [bash(c, 1 + j) for j, c in enumerate(proc)]
            if i == 3:  # the same steps inside a skill span are covered
                lines = [prompt("<command-name>/ship</command-name>", 0)]
                lines += [bash(c, 1 + j) for j, c in enumerate(proc)]
            (root / f"s{i}.jsonl").write_text("\n".join(lines) + "\n")

        sessions = [load(p) for p in sorted(root.glob("*.jsonl"))]
        table = tally(sessions, "2026-12-09")
        gram = ("git status", "uv run pytest", "git commit")
        assert len(table[gram]["pre"]) == 3, table[gram]
        assert len(table[gram]["pre_covered"]) == 1
        assert maximal({g: v["pre"] for g, v in table.items()}) == [gram]
        assert covered_by(gram, {"skill:x": "git status uv run pytest"}) == ""
        sig, fired, hand = firing(sessions, "ship", "2026-12-01")
        assert sig == [gram] and len(fired) == 1 and len(hand) == 3

    print("selftest ok")


if __name__ == "__main__":
    main(sys.argv[1:])

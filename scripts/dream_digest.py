#!/usr/bin/env python3
"""Turn Claude Code session transcripts into short digests for /dream.

Usage:
    dream_digest.py collect [--repo DIR] [--out DIR] [--since TIME]
                            [--transcripts-dir DIR]... [--max-sessions N]
    dream_digest.py mark [--repo DIR]

collect reads the transcripts of the sessions that ran in a repo,
writes one redacted digest per session and prints an index of them.
mark records that those sessions have been reported, so the next
collect starts after them. Sessions over --max-sessions are kept in a
backlog and read by the next run.

Standard library only. Runs on Python 3.9 (stock macOS python3).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

# --- Transcript format ------------------------------------------------
# Every Claude Code key and marker this script reads. The format is
# internal to Claude Code: when it changes, the fix belongs here. Block
# keys (type, text, name, input, id, is_error, tool_use_id) are the
# public Messages API's and are written inline.

KINDS = ("user", "assistant", "system")
TYPE = "type"
UUID = "uuid"
TIMESTAMP = "timestamp"
CWD = "cwd"
BRANCH = "gitBranch"
MESSAGE = "message"
CONTENT = "content"
IS_META = "isMeta"
IS_SIDECHAIN = "isSidechain"
IS_COMPACT_SUMMARY = "isCompactSummary"
PROMPT_SOURCE = "promptSource"
ORIGIN = "origin"
ORIGIN_KIND = "kind"
DENIAL_KIND = "toolDenialKind"
SUBTYPE = "subtype"
COMPACTION = "compact_boundary"
ATTRIBUTION_SKILL = "attributionSkill"
AGENT_TYPE = "agentType"

SYSTEM_SOURCE = "system"
HUMAN_ORIGIN = "human"
SOURCE_FLAGS = {
    "queued": "queued",
    "suggestion_accepted": "suggested",
    "sdk": "sdk",
}
REJECTED_KINDS = ("user-rejected", "cancelled")
INTERRUPT_PREFIX = "[Request interrupted by user"
COMMAND_PREFIX = "<command-"
MACHINE_PREFIXES = (
    "<task-notification>",
    COMMAND_PREFIX,
    "<local-command",
    "<bash-",
    "<system-reminder>",
)
COMMAND_NAME = re.compile(r"<command-name>/?([^<\s]+)</command-name>")
COMMAND_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.S)
PASTED = re.compile(r"<pasted_content[^>]*>.*?</pasted_content[^>]*>", re.S)
SKILL_TOOL = "Skill"
SHELL_TOOL = "Bash"
AGENT_TOOLS = ("Agent", "Task")
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
TARGET_KEYS = (
    "command",
    "file_path",
    "notebook_path",
    "pattern",
    "url",
    "query",
    "skill",
    "subagent_type",
    "description",
)

# --- This script's own names and limits -------------------------------

DREAM = re.compile(r"(^|[:/])dream$")
ANALYST = "dream-analyst"
EVAL_TRANSCRIPTS = "EVAL_DREAM_TRANSCRIPTS"
STAMP = "collect_started"
BACKLOG = "backlog"
FOREVER = "9999"
LABELS = {"failed": "FAIL", "denied": "DENIED", "rejected": "REJECTED"}

DIGEST_BYTES = 6000
PROMPT_BUDGET = 2000
LIST_BUDGET = 450
SECTION_OVERHEAD = 60
PROMPT_CHARS = 300
SUMMARY_CHARS = 120
THEN_CHARS = 80
ERROR_CHARS = 160
DRIFT_SAMPLE = 100
REWRITTEN = ("current_state.md", "session_log.md", "dream-steering.md")
# Old paths here are rejected or superseded options, not wrong memory.
HISTORY = ("decisions.md",)
CONVERSATION = re.compile(r'"type":\s?"(?:user|assistant|system)"')
REPEAT_MIN = 3
BATCH_FILES = 20
BATCH_BYTES = 80_000
STEERING_CHARS = 4000
STALE_SHOWN = 8
QUIET_MIN = 5
RECHECK_DAYS = 30

CD_PREFIX = re.compile(r"^cd\s+(\"[^\"]*\"|'[^']*'|\S+)\s*&&\s*")
REF = re.compile(r"`([^`\s]+)`")
LINE_SUFFIX = re.compile(r":\d+(-\d+)?$")
EXTENSION = re.compile(r"\.[A-Za-z]\w{0,5}$")
PENDING = re.compile(r"^### .*\[pending\]\s*$", re.M)
APPLIED = re.compile(
    r"^### (\d+)\. (.*?) \[applied\]\s*$\n(?:(?!### ).*\n)*?"
    r"- \*\*Match:\*\* (`[^`]+`.*)$",
    re.M,
)
APPLIED_TITLE = re.compile(r"^### (\d+)\. (.*?) \[applied\]\s*$", re.M)
# Every text on a Match line: a hook fix changes what a repeat looks
# like, so its Match line names the old error and the hook's denial.
MATCH_TEXT = re.compile(r"`([^`]+)`")
BELOW_HEADING = re.compile(r"^## Below threshold\s*$", re.M)
BELOW_ITEM = re.compile(r"^- (.*?)(?:, match `([^`]+)`)? \((\d+) sessions?\b")

# Bounded repeats ({0,40}) keep these linear on long runs of word
# characters, such as a base64 blob in a command.
SECRET_NAME = (
    r"(?:key|token|secret|passw(?:or)?d|pwd|credentials?"
    r"|(?<![A-Za-z])(?:pass|auth))(?![A-Za-z])"
)
REDACTED = "[REDACTED]"
REDACTIONS = [
    (
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?"
            r"(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z)",
            re.S,
        ),
        REDACTED,
    ),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), REDACTED),
    (re.compile(r"\b(?:gh[pousr]_|github_pat_)\w{20,}"), REDACTED),
    (re.compile(r"\bsk-[\w-]{20,}"), REDACTED),
    (re.compile(r"\bxox[abprs]-[\w-]{10,}"), REDACTED),
    (re.compile(r"\b(?:sk|rk)_(?:live|test)_[0-9A-Za-z]{10,}"), REDACTED),
    (re.compile(r"(hooks\.slack\.com/services/)[\w/]+"), rf"\1{REDACTED}"),
    # Not \b: it matched before every eyJ in "eyJ-eyJ-...", and each
    # start scanned the whole run for the dot. A JWT glued to a dash
    # is missed.
    (re.compile(r"(?<![\w-])eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]+"), REDACTED),
    (
        re.compile(r"\b(bearer|basic)\s+[\w.~+/=-]{16,}", re.I),
        rf"\1 {REDACTED}",
    ),
    # user:password@ in a URL. The user may be empty and the password
    # may hold a slash, but host:port/path is left alone.
    (
        re.compile(
            r"(://[^/\s:@]*):(?!\d{1,5}(?:[/?#\s]|$))\S{1,200}@",
        ),
        rf"\1:{REDACTED}@",
    ),
    # name=value and name: value, quoted or not, also when the quotes
    # are escaped inside a shell string.
    (
        re.compile(
            rf"({SECRET_NAME}[\w.-]{{0,40}}\\?[\"']?\s*[:=]\s*)"
            r"(\\?\"(?:[^\"\\]|\\.){0,400}\"|"
            r"\\?'(?:[^'\\]|\\.){0,400}'|\S+)",
            re.I,
        ),
        rf"\1{REDACTED}",
    ),
    (
        re.compile(r"((?:^|\s)(?:-u|--user)[\s=]+[^\s:]+):\S+"),
        rf"\1:{REDACTED}",
    ),
    (re.compile(r"(\bsshpass\s+-p\s*)\S+"), rf"\1{REDACTED}"),
    (
        re.compile(r"(\blogin\b[^\n|;&]{0,200}?\s-p[\s=]+)\S+"),
        rf"\1{REDACTED}",
    ),
    # mysql takes the password glued to -p; "-p app" prompts instead.
    (
        re.compile(r"(\bmysql\w*\b[^\n|;&]{0,200}?\s-p)(?=[^\s-])\S+"),
        rf"\1{REDACTED}",
    ),
    (
        re.compile(
            rf"(--?[\w-]{{0,30}}{SECRET_NAME}[\w-]{{0,30}}\s+)(\S+)", re.I
        ),
        rf"\1{REDACTED}",
    ),
]


# --- Text helpers -----------------------------------------------------


def redact(text: str) -> str:
    """Replace anything shaped like a credential with a marker.

    A transcript can hold half an emoji. That is replaced as well, so
    the result can always be encoded.
    """
    text = text.encode("utf-8", "replace").decode("utf-8")
    for pattern, replacement in REDACTIONS:
        text = pattern.sub(replacement, text)

    return text


def clean(text: object, limit: int) -> str:
    """Redact a field, flatten it to one line and cut it to a length.

    Redaction comes before the cut, so half a secret is never left over.
    """
    flat = " ".join(redact(str(text)).split())
    if len(flat) > limit:
        return flat[:limit] + "..."

    return flat


def shorten(text: str, repo: str) -> str:
    """Make paths relative to the repo and hide the home folder."""
    return text.replace(f"{repo}/", "").replace(str(Path.home()), "~")


def normal(text: str, repo: str) -> str:
    """A command or path on one line, without a leading cd to the root.

    A cd anywhere else stays: the same command in two folders is two
    patterns.
    """
    # shortcut: a session started in a subfolder runs plain commands
    # there, and they count as the root's. Track the record's cwd if
    # that ever merges real patterns.
    flat = " ".join(text.split())
    cd = CD_PREFIX.match(flat)
    if cd:
        target = os.path.expanduser(cd.group(1).strip("\"'"))
        if os.path.normpath(target) in (os.path.normpath(repo), "."):
            flat = flat[cd.end() :]

    return shorten(flat, repo)


def text_of(content: object) -> str:
    """The plain text of a message or tool result."""
    if isinstance(content, str):
        return content

    if not isinstance(content, list):
        return ""

    return "\n".join(
        str(block.get("text", ""))
        for block in content
        if isinstance(block, dict) and block.get("type") == "text"
    )


def blocks(record: dict, kind: str) -> list[dict]:
    """The content blocks of one type in a record's message."""
    content = record[MESSAGE].get(CONTENT)
    if not isinstance(content, list):
        return []

    return [
        block
        for block in content
        if isinstance(block, dict) and block.get("type") == kind
    ]


def target(tool_input: object) -> str:
    """The one argument that says what a tool call was aimed at."""
    if not isinstance(tool_input, dict):
        return ""

    for key in TARGET_KEYS:
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            return value

    return next((v for v in tool_input.values() if isinstance(v, str)), "")


# --- What a session contains ------------------------------------------


@dataclass
class Call:
    """One tool call and how it ended.

    Attributes:
        tool: Tool name.
        text: Raw command, path or pattern the call was aimed at.
        time: Timestamp of the call.
        agent: Subagent type, empty in the main session.
        outcome: ok, failed, denied, rejected or no result.
        denial: Why it was denied, when it was.
        error: Raw text of the error result.
    """

    tool: str
    text: str
    time: str
    agent: str = ""
    outcome: str = "no result"
    denial: str = ""
    error: str = ""


@dataclass
class Prompt:
    """Something the user typed, with what the transcript says about it."""

    flags: list[str]
    text: str


@dataclass
class Interrupt:
    """The user pressing escape, and the call it cut off or followed."""

    time: str
    how: str
    call: Call | None


@dataclass
class Session:
    """Everything one session's digest is built from."""

    sid: str
    date: str = ""
    branch: str = ""
    prompts: list[Prompt] = field(default_factory=list)
    streams: list[list[Call]] = field(default_factory=list)
    interrupts: list[Interrupt] = field(default_factory=list)
    skills: set[str] = field(default_factory=set)
    compactions: int = 0

    @property
    def calls(self) -> list[Call]:
        """Every tool call, main session first, then each subagent."""
        return [call for stream in self.streams for call in stream]

    @property
    def active(self) -> bool:
        """Whether the session has a prompt or something that went wrong.

        Anything else, such as a bare /load, has nothing to learn from
        and would only pad the session count prevalence is measured by.
        """
        # shortcut: a promptless stretch that only repeats a command is
        # dropped too; count repeats here if /dream misses procedures.
        wrong = any(call.outcome in LABELS for call in self.calls)
        return bool(self.prompts or self.interrupts or wrong)

    def note(self, record: dict) -> None:
        """Take the date and branch from the first records in scope."""
        self.date = self.date or record[TIMESTAMP][:10]
        self.branch = self.branch or str(record.get(BRANCH) or "")


@dataclass
class Stats:
    """How much of what was read looked like a transcript."""

    lines: int = 0
    malformed: int = 0
    seen: int = 0
    recognised: int = 0

    def summary(self) -> list[str]:
        """The index line for these counts, plus a warning on drift."""
        share = 100 * self.recognised // self.seen if self.seen else 0
        lines = [
            f"RECORDS: {self.seen} conversation records read, "
            f"{share}% recognised, {self.malformed} malformed lines"
        ]
        # A quiet session has a few bookkeeping lines and no
        # conversation: only a real sample counts as drift.
        missing = self.seen == 0 and self.lines >= DRIFT_SAMPLE
        if missing or (self.seen >= 10 and share < 90):
            lines.append(
                "WARNING: transcript format not recognised "
                f"({self.recognised} of {self.lines} lines). Claude Code "
                "may have changed it: treat this run as incomplete."
            )

        return lines


def is_human(record: dict, text: str) -> bool:
    """Whether a user record is something the user typed."""
    flagged = (IS_META, IS_COMPACT_SUMMARY, IS_SIDECHAIN)
    if any(record.get(key) for key in flagged):
        return False

    origin = record.get(ORIGIN)
    kind = origin.get(ORIGIN_KIND) if isinstance(origin, dict) else None
    if kind not in (None, HUMAN_ORIGIN):
        return False

    if record.get(PROMPT_SOURCE) == SYSTEM_SOURCE:
        return False

    return bool(text) and not text.startswith(MACHINE_PREFIXES)


def is_dream(record: dict) -> bool:
    """Whether a record starts or belongs to a /dream run."""
    if DREAM.search(str(record.get(ATTRIBUTION_SKILL) or "")):
        return True

    if record[TYPE] == "system":
        return False

    command = COMMAND_NAME.search(text_of(record[MESSAGE].get(CONTENT)))
    if command and DREAM.search(command.group(1)):
        return True

    return any(
        block.get("name") == SKILL_TOOL
        and DREAM.search(target(block.get("input")))
        for block in blocks(record, "tool_use")
    )


class Stream:
    """Reads one transcript file in order and fills in its session."""

    def __init__(self, session: Session, agent: str = "") -> None:
        """Start a stream for the main session or one subagent."""
        self.session = session
        self.agent = agent
        self.calls: list[Call] = []
        self.pending: dict[str, Call] = {}
        self.last: Call | None = None
        self.signal = ""
        session.streams.append(self.calls)

    def feed(self, record: dict) -> None:
        """Take in the next record."""
        kind = record[TYPE]
        if kind == "assistant":
            self._calls(record)
        elif kind == "user":
            self._user(record)
        elif record.get(SUBTYPE) == COMPACTION:
            self.session.compactions += 1

    def _calls(self, record: dict) -> None:
        for block in blocks(record, "tool_use"):
            call = Call(
                str(block.get("name")),
                target(block.get("input")),
                record[TIMESTAMP],
                self.agent,
            )
            self.calls.append(call)
            self.pending[str(block.get("id"))] = call
            self.last = call
            if call.tool == SKILL_TOOL:
                self.session.skills.add(call.text)

        # Claude carried on after a rejection: a later prompt is not
        # a reply to it.
        if self.last and self.signal == "rejection":
            self.signal = ""

    def _user(self, record: dict) -> None:
        results = blocks(record, "tool_result")
        for block in results:
            self._result(record, block)

        if results:
            return

        text = text_of(record[MESSAGE].get(CONTENT)).strip()
        if text.startswith(INTERRUPT_PREFIX):
            self._interrupt(record)
        elif text.startswith(COMMAND_PREFIX):
            self._command(record, text)
        elif is_human(record, text):
            self._prompt(record, text)

    def _result(self, record: dict, block: dict) -> None:
        call = self.pending.pop(str(block.get("tool_use_id")), None)
        if call is None:
            return

        if not block.get("is_error"):
            call.outcome = "ok"
            return

        call.error = text_of(block.get(CONTENT))
        denial = record.get(DENIAL_KIND)
        if denial in REJECTED_KINDS:
            call.outcome = "rejected"
            self.signal = "rejection"
        elif denial:
            call.outcome = "denied"
            call.denial = str(denial)
        else:
            call.outcome = "failed"

    def _interrupt(self, record: dict) -> None:
        running = list(self.pending.values())[-1:]
        if running:
            cut = Interrupt(record[TIMESTAMP], "during", running[0])
        elif self.last:
            cut = Interrupt(record[TIMESTAMP], "after", self.last)
        else:
            cut = Interrupt(record[TIMESTAMP], "", None)

        self.session.interrupts.append(cut)
        self.pending.clear()
        self.signal = "interrupt"

    def _command(self, record: dict, text: str) -> None:
        name = COMMAND_NAME.search(text)
        if not name:
            return

        self.session.skills.add(name.group(1))
        args = COMMAND_ARGS.search(text)
        if args and args.group(1).strip():
            self._prompt(record, f"/{name.group(1)} {args.group(1)}")

    def _prompt(self, record: dict, text: str) -> None:
        source = record.get(PROMPT_SOURCE)
        flag = SOURCE_FLAGS.get(source) if isinstance(source, str) else None
        flags = [flag] if flag else []
        if self.signal:
            flags.append(f"after-{self.signal}")

        text = PASTED.sub("[pasted text]", text)
        self.session.prompts.append(Prompt(flags, text))
        self.signal = ""
        self.last = None


# --- Reading transcripts ----------------------------------------------


def well_formed(record: dict) -> bool:
    """Whether a conversation record has the keys this script needs."""
    stamped = isinstance(record.get(UUID), str) and isinstance(
        record.get(TIMESTAMP), str
    )
    if record[TYPE] == "system":
        return stamped

    return stamped and isinstance(record.get(MESSAGE), dict)


def read_records(path: Path, stats: Stats) -> list[dict]:
    """Parse one transcript file, keeping its conversation records."""
    records = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue

            stats.lines += 1
            # Most lines are bookkeeping, some of them megabytes long:
            # only the ones that can be conversation are parsed.
            if not CONVERSATION.search(line):
                whole = line.startswith("{") and line.endswith("}")
                stats.malformed += 0 if whole else 1
                continue

            try:
                record = json.loads(line)
            except ValueError:
                stats.malformed += 1
                continue

            if not isinstance(record, dict) or record.get(TYPE) not in KINDS:
                continue

            stats.seen += 1
            if well_formed(record):
                stats.recognised += 1
                records.append(record)

    return records


def opens_turn(record: dict) -> bool:
    """Whether a record is the user starting something new."""
    if record[TYPE] != "user" or blocks(record, "tool_result"):
        return False

    text = text_of(record[MESSAGE].get(CONTENT)).strip()
    if text.startswith(INTERRUPT_PREFIX) or record.get(IS_META):
        return False

    return text.startswith(COMMAND_PREFIX) or is_human(record, text)


def outside_dreams(
    records: list[dict],
) -> tuple[list[dict], list[tuple[str, str]]]:
    """Split a session's /dream turns off from the rest of it.

    A turn runs from the /dream command to the user's next prompt. A
    dream never studies its own work, and what the user does next in
    the same session is still read.

    Returns:
        The records outside any turn, and when each turn ran.
    """
    kept: list[dict] = []
    spans: list[tuple[str, str]] = []
    start = ""
    for record in records:
        if is_dream(record):
            start = start or record[TIMESTAMP]
        elif start and opens_turn(record):
            spans.append((start, record[TIMESTAMP]))
            start = ""

        if not start:
            kept.append(record)

    if start:
        spans.append((start, FOREVER))

    return kept, spans


def in_scope(records: list[dict], since: str, seen: set[str]) -> list[dict]:
    """Drop records at or before since, or already read elsewhere.

    A resumed session replays the records of the one it continues, so
    the same uuid can sit in two files.
    """
    kept = []
    for record in records:
        fresh = since < record[TIMESTAMP]
        if fresh and record[UUID] not in seen:
            seen.add(record[UUID])
            kept.append(record)

    return kept


def agent_type(transcript: Path) -> str:
    """The subagent type recorded beside a subagent transcript."""
    try:
        beside = transcript.with_suffix(".meta.json")
        meta = json.loads(beside.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "agent"

    if not isinstance(meta, dict):
        return "agent"

    return str(meta.get(AGENT_TYPE) or "agent")


def subagent_files(path: Path) -> list[tuple[str, Path]]:
    """A session's subagent transcripts, without /dream's own analysts."""
    folder = path.parent / path.stem / "subagents"
    found = [(agent_type(sub), sub) for sub in folder.glob("agent-*.jsonl")]

    return sorted(pair for pair in found if not pair[0].endswith(ANALYST))


def load_session(
    path: Path,
    since: str,
    seen: set[str],
    stats: Stats,
) -> Session:
    """Read one session and its subagents, without its /dream turns.

    The turns are found before the time window is applied, so one that
    began before since still hides the rest of itself.
    """
    records, spans = outside_dreams(read_records(path, stats))
    session = Session(path.stem)
    main = Stream(session)
    for record in in_scope(records, since, seen):
        session.note(record)
        main.feed(record)

    for agent, sub in subagent_files(path):
        stream = Stream(session, agent)
        for record in in_scope(read_records(sub, stats), since, seen):
            when = record[TIMESTAMP]
            if not any(start <= when < end for start, end in spans):
                stream.feed(record)

    return session


# --- Finding transcripts ----------------------------------------------


def project_slug(path: str) -> str:
    """The folder name Claude Code gives a project's transcripts."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def git(folder: Path, *args: str) -> str:
    """The output of a git command, or nothing when it fails."""
    try:
        found = subprocess.run(
            ["git", "-C", str(folder), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return ""

    return found.stdout if found.returncode == 0 else ""


def repo_root(start: str | None) -> Path:
    """The git root of a folder, or the folder when it has none."""
    folder = Path(start or os.environ.get("CLAUDE_PROJECT_DIR") or ".")
    folder = folder.resolve()
    top = git(folder, "rev-parse", "--show-toplevel").strip()

    return Path(top).resolve() if top else folder


def first_cwd(path: Path) -> str:
    """The folder a session began in, or nothing when its first lines
    do not say."""
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for _, line in zip(range(50), handle):
                try:
                    cwd = json.loads(line).get(CWD)
                except (ValueError, AttributeError):
                    continue

                if isinstance(cwd, str):
                    return cwd
    except OSError:
        pass

    return ""


def inside(cwd: str, repo: str) -> bool:
    """Whether a folder is the repo or lies under it."""
    return cwd == repo or cwd.startswith(f"{repo}/")


def transcript_files(repo: Path, extra: list[str]) -> list[Path]:
    """Every transcript that belongs to the repo, oldest first."""
    config = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
    projects = Path(config) / "projects"
    root = str(repo)
    slug = project_slug(root)
    # Two paths can share a folder name (app/web, app-web and app.web),
    # so the name never says whose session it is. One in the repo's own
    # folder is dropped only when it names another path.
    own = (projects / slug).glob("*.jsonl")
    files = {f for f in own if inside(first_cwd(f) or root, root)}
    for folder in projects.glob(f"{slug}-*"):
        nested = folder.glob("*.jsonl")
        files.update(f for f in nested if inside(first_cwd(f), root))

    # The plugin-eval sandbox can't read its config folder and passes only
    # EVAL_* variables, so an eval case names its fixture transcripts here.
    fixtures = os.environ.get(EVAL_TRANSCRIPTS)
    for folder in [*extra, *([fixtures] if fixtures else [])]:
        files.update(Path(folder).glob("*.jsonl"))

    return sorted(files, key=lambda f: (f.stat().st_mtime, f.name))


def since_epoch(since: str) -> float:
    """A since value as seconds, or 0 when it is not a full time."""
    try:
        return datetime.fromisoformat(since.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def read_backlog(dream: Path) -> dict[str, str]:
    """Sessions an earlier run had no room for.

    Returns:
        Each session's file name without its suffix, with the since
        value of the run that left it.
    """
    path = dream / BACKLOG
    if not path.is_file():
        return {}

    waiting = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        since, _, name = line.partition("\t")
        if name:
            waiting[name] = since

    return waiting


def select(
    files: list[Path],
    since: str,
    limit: int,
    waiting: dict[str, str],
) -> tuple[list[Path], list[Path]]:
    """The newest transcripts that still need reading, and the older
    ones the limit leaves for the next run."""
    floor = since_epoch(since)
    fresh = [
        f for f in files if f.stem in waiting or f.stat().st_mtime > floor
    ]
    spare = max(0, len(fresh) - limit)

    return fresh[spare:], fresh[:spare]


def load_all(
    files: list[Path],
    since: str,
    waiting: dict[str, str],
    stats: Stats,
) -> tuple[list[Session], int]:
    """Read every session that can be read, and count the rest."""
    seen: set[str] = set()
    loaded, unreadable = [], 0
    for path in files:
        start = waiting.get(path.stem, since)
        try:
            loaded.append(load_session(path, start, seen, stats))
        except Exception:
            # The format is not ours: one transcript this script cannot
            # read must not cost the user every other session.
            unreadable += 1

    return loaded, unreadable


# --- Writing a digest -------------------------------------------------


def summary(call: Call, repo: str) -> str:
    """What a call was aimed at, safe to print."""
    return clean(normal(call.text, repo), SUMMARY_CHARS)


def head(call: Call) -> str:
    """A call's subagent, when it has one, and its tool."""
    agent = f"[{clean(call.agent, 40)}] " if call.agent else ""

    return f"{agent}{clean(call.tool, 60)}"


def error_lines(text: str, repo: str) -> list[str]:
    """The first and last lines of an error, redacted and indented."""
    lines = [line.strip() for line in redact(text).splitlines()]
    lines = [line for line in lines if line]
    picked = lines[:1] + lines[1:][-1:]

    return [f"    {shorten(line, repo)[:ERROR_CHARS]}" for line in picked]


def event(stream: list[Call], at: int, repo: str) -> str:
    """One failed, denied or rejected call, and what came next."""
    call = stream[at]
    title = f"- {LABELS[call.outcome]} {head(call)}: {summary(call, repo)}"
    if call.denial:
        title += f" ({clean(call.denial, 40)})"

    lines = [title, *error_lines(call.error, repo)]
    later = stream[at + 1 :]
    retry = next((c for c in later if c.tool == call.tool), None)
    if retry and call.outcome != "rejected":
        tried = clean(normal(retry.text, repo), THEN_CHARS)
        lines.append(f"    then: {head(retry)} `{tried}` {retry.outcome}")

    return "\n".join(lines)


def interrupt_line(cut: Interrupt, repo: str) -> str:
    """One interrupt, with the call it cut off or followed."""
    if cut.call is None:
        return "- INTERRUPT"

    what = f"{head(cut.call)}: {summary(cut.call, repo)}"

    return f"- INTERRUPT {cut.how} {what}"


def events(session: Session, repo: str) -> list[str]:
    """Everything that went wrong in a session, in time order."""
    cuts = session.interrupts
    found = [(cut.time, interrupt_line(cut, repo)) for cut in cuts]
    for stream in session.streams:
        found += [
            (call.time, event(stream, at, repo))
            for at, call in enumerate(stream)
            if call.outcome in LABELS
        ]

    return [text for _, text in sorted(found, key=lambda pair: pair[0])]


def counts(session: Session) -> str:
    """The digest line of totals."""
    calls = session.calls
    ended = Counter(call.outcome for call in calls)
    spawned = sum(call.tool in AGENT_TOOLS for call in calls)

    return (
        f"COUNTS: prompts {len(session.prompts)}, "
        f"tool calls {len(calls)}, failed {ended['failed']}, "
        f"denied {ended['denied']}, rejected {ended['rejected']}, "
        f"interrupts {len(session.interrupts)}, "
        f"compactions {session.compactions}, subagents {spawned}"
    )


def prompt_lines(prompts: list[Prompt], repo: str) -> list[str]:
    """Numbered prompts, each with its flags."""
    lines = []
    for number, prompt in enumerate(prompts, 1):
        flags = f"[{', '.join(prompt.flags)}] " if prompt.flags else ""
        text = clean(shorten(prompt.text, repo), PROMPT_CHARS)
        lines.append(f"{number}. {flags}{text}")

    return lines


def repeats(session: Session, repo: str) -> list[str]:
    """Shell commands a session ran several times."""
    runs = Counter(
        normal(call.text, repo)
        for call in session.calls
        if call.tool == SHELL_TOOL
    )

    return [
        f"- {times}x {SHELL_TOOL}: {clean(command, SUMMARY_CHARS)}"
        for command, times in runs.most_common(6)
        if times >= REPEAT_MIN
    ]


def edits(session: Session, repo: str) -> list[str]:
    """The files a session edited most."""
    files = Counter(
        normal(call.text, repo)
        for call in session.calls
        if call.tool in EDIT_TOOLS and call.outcome == "ok"
    )

    return [
        f"- {times} edits {clean(path, SUMMARY_CHARS)}"
        for path, times in files.most_common(6)
    ]


def fit(
    items: list[str],
    budget: int,
    order: list[int] | None = None,
) -> list[str]:
    """The items that fit in a byte budget, in their original order.

    Args:
        items: Lines or blocks of lines.
        budget: Bytes the kept items may take.
        order: Positions to keep first when not everything fits.

    Returns:
        The kept items, then a note counting the ones left out.
    """
    kept, used = [], 0
    for at in order or range(len(items)):
        used += len(items[at].encode()) + 1
        if used > budget:
            break

        kept.append(at)

    shown = [items[at] for at in sorted(kept)]
    if len(shown) < len(items):
        shown.append(f"({len(items) - len(shown)} more not shown)")

    return shown


def section(
    title: str,
    items: list[str],
    budget: int,
    order: list[int] | None = None,
) -> list[str]:
    """A titled list cut to its budget, or nothing when it is empty."""
    if not items:
        return []

    return [title, *fit(items, budget, order)]


def cap(text: str) -> str:
    """Cut a digest to the size limit on a line boundary."""
    data = text.encode()
    if len(data) <= DIGEST_BYTES:
        return text

    kept = data[: DIGEST_BYTES - 20].decode(errors="ignore")

    return kept[: kept.rfind("\n") + 1] + "(cut to fit)\n"


def short_ids(sessions: list[Session]) -> list[str]:
    """Eight characters of each session id, the whole id when taken."""
    taken: set[str] = set()
    names = []
    for session in sessions:
        name = session.sid[:8]
        if name in taken:
            name = session.sid

        taken.add(name)
        names.append(name)

    return names


def digest(session: Session, repo: str, name: str) -> str:
    """The whole digest of one session, titled with its short id."""
    title = f"SESSION: {name} | {session.date}"
    if session.branch:
        title += f" | branch {clean(session.branch, 60)}"

    top = [title, counts(session)]
    if session.skills:
        names = sorted(session.skills)[:12]
        top.append("SKILLS: " + ", ".join(clean(n, 60) for n in names))

    prompts = session.prompts
    # The first prompt and the flagged ones say most about corrections.
    first = sorted(
        range(len(prompts)),
        key=lambda at: (at > 0 and not prompts[at].flags, at),
    )
    top += section(
        "PROMPTS:", prompt_lines(prompts, repo), PROMPT_BUDGET, first
    )
    tail = section("REPEATS:", repeats(session, repo), LIST_BUDGET)
    tail += section("EDITS:", edits(session, repo), LIST_BUDGET)
    # Events get whatever room the rest leaves: they carry the most.
    used = sum(len(line.encode()) + 1 for line in top + tail)
    room = DIGEST_BYTES - used - SECTION_OVERHEAD
    lines = top + section("EVENTS:", events(session, repo), room) + tail

    # The second pass is a net for any field that skipped clean().
    return cap(redact("\n".join(lines) + "\n"))


# --- The index --------------------------------------------------------


def shared(sessions: list[Session], outcome: str, repo: str) -> list[str]:
    """Calls that ended one way in two or more sessions."""
    seen: Counter = Counter()
    for session in sessions:
        seen.update(
            {
                (clean(call.tool, 60), summary(call, repo))
                for call in session.calls
                if call.outcome == outcome
            }
        )

    return [
        f"- {tool} `{text}`: {times} of {len(sessions)} sessions"
        for (tool, text), times in seen.most_common(6)
        if times >= 2
    ]


def context_files(repo: Path) -> list[Path]:
    """The always-loaded and memory files a repo has."""
    files = [repo / "CLAUDE.md", repo / ".claude" / "CLAUDE.md"]
    files += sorted((repo / ".claude" / "rules").rglob("*.md"))
    files += sorted((repo / ".memories").glob("*.md"))

    return [
        path for path in files if path.is_file() and path.name not in REWRITTEN
    ]


def on_disk(path: Path) -> bool:
    """Whether a file or folder is there. A name too long to exist is not."""
    try:
        return path.exists()
    except OSError:
        return False


def named_folders(repo: Path, texts: list[str]) -> set[Path]:
    """The repo root, the folders the context files name, and their parents.

    A path such as `v0/` is often meant under one of these, and folders
    git ignores are missing from `git ls-files`.
    """
    folders = {Path()}
    for text in texts:
        for token in REF.findall(text):
            if token.startswith("/") or ".." in token:
                continue

            folder = repo / token
            if on_disk(folder) and folder.is_dir():
                folders.update((Path(token), *Path(token).parents))

    return folders


def in_repo(
    path: str, repo: Path, tracked: list[str], folders: set[Path]
) -> bool:
    """Whether a path exists from a named folder or from a subfolder.

    Docs often give paths from a package folder, not the root.
    """
    if any(on_disk(repo / folder / path) for folder in folders):
        return True

    return ends_one_of(path, tracked)


def ends_one_of(path: str, names: list[str]) -> bool:
    """Whether one of these /-prefixed names ends with the path.

    A folder path may also sit in the middle of a name.
    """
    probe = f"/{path}"
    if path.endswith("/"):
        return any(probe in name for name in names)

    return any(name.endswith(probe) for name in names)


def past_paths(repo: Path, paths: list[str]) -> list[str] | None:
    """The /-prefixed names in git history that end like these paths.

    None when the repo has no commits, so history rules nothing out.
    """
    if not paths or not git(repo, "rev-parse", "--verify", "-q", "HEAD"):
        return None

    # A path such as pages/[id].tsx is literal: wrap glob characters.
    specs = [
        ":(glob)**/"
        + re.sub(r"([\[?*])", r"[\1]", path)
        + ("**" if path.endswith("/") else "")
        for path in paths
    ]
    found = git(
        repo,
        "log",
        "--all",
        "--no-renames",
        "--format=",
        "--name-only",
        "--",
        *specs,
    )

    return [f"/{name}" for name in set(found.splitlines()) if name]


def repo_path(token: str) -> str:
    """A backticked token as a repo path, or empty when it is not one.

    Only tokens with a slash and a file extension (or a trailing slash)
    count. Hidden folders are skipped: they hold optional or ignored
    files that are often absent on purpose.
    """
    path = LINE_SUFFIX.sub("", token)
    path = path[2:] if path.startswith("./") else path
    plain = "/" in path and not re.search(r"[<>*{}$]|://", path)
    if not plain or path.startswith(("/", "~", ".", "-")):
        return ""

    if path.endswith("/") or EXTENSION.search(path):
        return path

    return ""


def missing_refs(repo: Path) -> list[tuple[str, str]]:
    """Backticked repo paths in context files that are not there now.

    Returns:
        Each as its `file:line token` reference and the path it names.
    """
    tracked = [f"/{name}" for name in git(repo, "ls-files").splitlines()]
    texts = {
        source: source.read_text(encoding="utf-8", errors="replace")
        for source in context_files(repo)
    }
    folders = named_folders(repo, list(texts.values()))
    missing = []
    for source, text in texts.items():
        if source.name in HISTORY:
            continue

        lines = text.splitlines()
        for number, line in enumerate(lines, 1):
            for token in REF.findall(line):
                path = repo_path(token)
                if path and not in_repo(path, repo, tracked, folders):
                    where = source.relative_to(repo)
                    missing.append((f"{where}:{number} `{token}`", path))

    return missing


def stale_refs(repo: Path) -> list[str]:
    """Paths in context files that the repo once had and has no longer.

    A remote branch, a domain, a build folder or a folder named in
    another repo was never here, so it is not stale.
    """
    missing = missing_refs(repo)
    history = past_paths(repo, [path for _, path in missing])

    return [
        ref
        for ref, path in missing
        if history is None or ends_one_of(path, history)
    ]


def steering(repo: Path) -> list[str]:
    """The user's standing instructions for /dream, when there are any."""
    path = repo / ".memories" / "dream-steering.md"
    if not path.is_file():
        return []

    # Redacted before the cut, so half a secret is never left over.
    text = redact(path.read_text(encoding="utf-8", errors="replace").strip())
    if len(text) > STEERING_CHARS:
        whole = text[:STEERING_CHARS].rsplit("\n", 1)[0]
        text = f"{whole}\n(cut: read .memories/dream-steering.md for the rest)"

    return ["STEERING (.memories/dream-steering.md):", text]


def pending_report(dream: Path, repo: Path) -> list[str]:
    """The newest report that still has proposals waiting for review."""
    reports = sorted(dream.glob("*.md"), key=lambda f: f.stat().st_mtime)
    for report in reversed(reports):
        text = report.read_text(encoding="utf-8", errors="replace")
        waiting = len(PENDING.findall(text))
        if waiting:
            where = report.relative_to(repo)
            return [f"PENDING REPORT: {where} ({waiting} pending)"]

    return []


def reports(dream: Path) -> list[Path]:
    """Earlier dream reports, oldest first by the date in their name."""
    found = dream.glob("*.md") if dream.is_dir() else []

    return sorted(found, key=lambda f: (f.stem[:10], len(f.stem), f.stem))


def matched(sessions: list[Session], text: str, after: str = "") -> int:
    """Sessions with a call that went wrong on a later day and names text."""
    return len(matching(sessions, [text], after)[0])


def matching(
    sessions: list[Session], texts: list[str], after: str = ""
) -> tuple[set[str], list[str]]:
    """Sessions where any of texts named a later failure, and texts seen."""
    hit, seen = set(), set()
    for session in sessions:
        for call in session.calls:
            if call.outcome not in LABELS or call.time[:10] <= after:
                continue
            said = f"{call.text}\n{call.error}"
            found = {text for text in texts if text in said}
            if found:
                hit.add(session.sid)
                seen |= found

    return hit, [t for t in texts if t in seen]


def recurred(dream: Path, sessions: list[Session]) -> list[str]:
    """Applied fixes whose Match text turns up in a failure since."""
    lines = []
    for report in reports(dream):
        text = report.read_text(encoding="utf-8", errors="replace")
        for number, title, line in APPLIED.findall(text):
            # shortcut: the report's date stands in for when it was
            # applied; record an applied date if reviews start lagging.
            texts = MATCH_TEXT.findall(line)
            hit, seen = matching(sessions, texts, report.stem[:10])
            if hit:
                name = f"{report.name} #{number} {clean(title, 80)}"
                said = " or ".join(f"`{clean(t, 80)}`" for t in seen)
                where = f"in {len(hit)} of {len(sessions)} sessions"
                lines.append(f"- {name}: {said} {where}")

    return titled("RECURRED AFTER FIX:", lines)


def quiet(dream: Path, sessions: list[Session], since: str) -> list[str]:
    """Applied fixes from before this window that no failure named since."""
    if len(sessions) < QUIET_MIN or not since:
        return []

    lines = []
    for report in reports(dream):
        if report.stem[:10] >= since[:10]:
            continue
        text = report.read_text(encoding="utf-8", errors="replace")
        for number, title, line in APPLIED.findall(text):
            if not matching(sessions, MATCH_TEXT.findall(line))[0]:
                name = f"{report.name} #{number} {clean(title, 80)}"
                lines.append(f"{name}: 0 of {len(sessions)} sessions")

    return titled("QUIET SINCE APPLIED:", first(lines, STALE_SHOWN))


def untracked(dream: Path, sessions: list[Session], since: str) -> list[str]:
    """Applied fixes from before this window with no Match text to count.

    One that a report from the last RECHECK_DAYS names was checked then.
    """
    if len(sessions) < QUIET_MIN or not since:
        return []

    texts = {
        report: report.read_text(encoding="utf-8", errors="replace")
        for report in reports(dream)
    }
    today = datetime.now(timezone.utc).date()
    cutoff = (today - timedelta(days=RECHECK_DAYS)).isoformat()
    recent = "\n".join(
        text for report, text in texts.items() if report.stem[:10] > cutoff
    )
    lines = []
    for report, text in texts.items():
        if report.stem[:10] >= since[:10]:
            continue
        counted = {number for number, _, _ in APPLIED.findall(text)}
        for number, title in APPLIED_TITLE.findall(text):
            name = f"{report.name} #{number}"
            checked = re.search(rf"{re.escape(name)}(?!\d)", recent)
            if number not in counted and not checked:
                lines.append(f"{name} {clean(title, 80)}")

    return titled(
        "APPLIED, NOT TRACKED (no Match text):", first(lines, STALE_SHOWN)
    )


def below_before(dream: Path, sessions: list[Session]) -> list[str]:
    """The last report's below-threshold items, counted again this run."""
    last = reports(dream)[-1:]
    text = (
        last[0].read_text(encoding="utf-8", errors="replace") if last else ""
    )
    heading = BELOW_HEADING.search(text)
    if not heading:
        return []

    lines = []
    for line in text[heading.end() :].lstrip("\n").splitlines():
        if not line.startswith("- "):
            break
        item = BELOW_ITEM.match(line)
        if not item:
            continue

        what, pattern, before = clean(item[1], 120), item[2], int(item[3])
        if pattern:
            now = matched(sessions, pattern)
            total = f"{before + now} sessions"
            lines.append(f"- {what}: {before} before, {now} now, {total}")
        else:
            lines.append(f"- {what}: {before} before, no match text")

    return titled(f"BELOW THRESHOLD BEFORE ({last[0].name}):", lines)


def next_report(dream: Path) -> Path:
    """A report path for today that is not taken yet."""
    today = datetime.now().strftime("%Y-%m-%d")
    path, number = dream / f"{today}.md", 1
    while path.exists():
        number += 1
        path = dream / f"{today}-{number}.md"

    return path


def batches(digests: list[Path]) -> list[str]:
    """Digest file names grouped into loads one analyst can read."""
    groups: list[list[str]] = [[]]
    size = 0
    for path in digests:
        weight = path.stat().st_size
        full = len(groups[-1]) >= BATCH_FILES or size + weight > BATCH_BYTES
        if groups[-1] and full:
            groups.append([])
            size = 0

        groups[-1].append(path.name)
        size += weight

    return [
        f"{number}: {' '.join(names)}"
        for number, names in enumerate(groups, 1)
        if names
    ]


def titled(title: str, items: list[str]) -> list[str]:
    """A titled list, or nothing when it is empty."""
    return [title, *items] if items else []


def first(items: list[str], limit: int) -> list[str]:
    """The first items as a list, then a note counting the rest."""
    lines = [f"- {item}" for item in items[:limit]]
    if len(items) > limit:
        lines.append(f"({len(items) - limit} more not shown)")

    return lines


def relative(path: Path, repo: Path) -> str:
    """A path relative to the repo when it is inside it."""
    try:
        return str(path.relative_to(repo))
    except ValueError:
        return str(path)


# --- Commands ---------------------------------------------------------


def stamp(moment: datetime) -> str:
    """A time in the transcripts' own format, so strings compare in order."""
    utc = moment.astimezone(timezone.utc)

    return utc.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def now_iso() -> str:
    """The current time in the transcripts' own timestamp format."""
    return stamp(datetime.now(timezone.utc))


def utc_time(text: str) -> str:
    """A --since value as a transcript timestamp. No zone means UTC."""
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        message = f"not an ISO time: {text!r}"
        raise argparse.ArgumentTypeError(message) from None

    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)

    return stamp(moment)


def work_folder(dream: Path) -> Path:
    """Create this script's own folder, ignored by git, and empty it."""
    work = dream / "work"
    work.mkdir(parents=True, exist_ok=True)
    ignore = dream / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")

    for old in work.glob("*.md"):
        old.unlink()

    return work


def collect(repo: Path, args: argparse.Namespace) -> int:
    """Write a digest per session and print the index."""
    started = now_iso()
    dream = repo / ".memories" / "dream"
    if args.out:
        out = Path(args.out).resolve()
        out.mkdir(parents=True, exist_ok=True)
    else:
        try:
            out = work_folder(dream)
        except OSError as error:
            reason = f"{relative(dream, repo)}/: {error.strerror}"
            print(f"Cannot create {reason}.", file=sys.stderr)
            return 1

    last_run = dream / "last_run"
    since = args.since or (
        last_run.read_text(encoding="utf-8").strip()
        if last_run.is_file()
        else ""
    )
    waiting = read_backlog(dream)
    found = transcript_files(repo, args.transcripts_dir)
    files, left = select(found, since, args.max_sessions, waiting)
    stats = Stats()
    loaded, unreadable = load_all(files, since, waiting, stats)
    sessions = [session for session in loaded if session.active]
    root, digests = str(repo), []
    for session, name in zip(sessions, short_ids(sessions)):
        digests.append(out / f"{name}.md")
        digests[-1].write_text(
            digest(session, root, name), encoding="utf-8", errors="replace"
        )

    (out / STAMP).write_text(started + "\n", encoding="utf-8")
    later = "".join(f"{waiting.get(f.stem, since)}\t{f.stem}\n" for f in left)
    (out / BACKLOG).write_text(later, encoding="utf-8")
    lines = [
        f"REPO: {repo}",
        f"SINCE: {since or 'the oldest transcript'}",
        f"SESSIONS: {len(sessions)} analysed, "
        f"{len(loaded) - len(sessions)} with no prompt "
        "and nothing gone wrong, "
        f"{unreadable} unreadable, "
        f"{len(left)} older left for the next run, "
        f"{sum(f.stem in waiting for f in files)} carried over "
        "from the last run",
        *stats.summary(),
        *titled("FAILED IN 2+ SESSIONS:", shared(sessions, "failed", root)),
        *titled("DENIED IN 2+ SESSIONS:", shared(sessions, "denied", root)),
        *titled(
            "STALE REFS (backticked paths that no longer exist):",
            first(stale_refs(repo), STALE_SHOWN),
        ),
        *steering(repo),
        *recurred(dream, sessions),
        *quiet(dream, sessions, since),
        *untracked(dream, sessions, since),
        *below_before(dream, sessions),
        *pending_report(dream, repo),
        f"NEXT REPORT: {relative(next_report(dream), repo)}",
        f"DIGESTS: {relative(out, repo)}/",
        "BATCHES:",
        *(batches(digests) or ["(none)"]),
    ]
    print(redact("\n".join(lines)))

    return 0


def mark(repo: Path) -> int:
    """Record that the sessions collect just read have been reported."""
    dream = repo / ".memories" / "dream"
    stamp = dream / "work" / STAMP
    if not stamp.is_file():
        print("Nothing to mark: run collect first.", file=sys.stderr)
        return 1

    started = stamp.read_text(encoding="utf-8")
    (dream / "last_run").write_text(started, encoding="utf-8")
    left = stamp.with_name(BACKLOG)
    later = left.read_text(encoding="utf-8") if left.is_file() else ""
    (dream / BACKLOG).write_text(later, encoding="utf-8")
    print(f"Marked. The next collect starts after {started.strip()}.")

    return 0


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Read the command line."""
    parser = argparse.ArgumentParser(
        description="Digest Claude Code transcripts for /dream."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    gather = commands.add_parser("collect", help="write digests and an index")
    gather.add_argument("--repo", help="repo to analyse (default: this one)")
    gather.add_argument("--out", help="folder for the digests")
    gather.add_argument(
        "--since",
        type=utc_time,
        help="only records after this ISO time (UTC when it has no zone)",
    )
    gather.add_argument(
        "--transcripts-dir",
        action="append",
        default=[],
        help="another folder of transcripts to include (repeatable)",
    )
    gather.add_argument("--max-sessions", type=int, default=40)
    done = commands.add_parser("mark", help="record a finished report")
    done.add_argument("--repo", help="repo to mark (default: this one)")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run one command."""
    for stream in (sys.stdout, sys.stderr):
        # A transcript can hold half an emoji, and the locale may not
        # be UTF-8: neither may stop the index from being printed.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    args = parse_args(argv)
    repo = repo_root(args.repo)
    if args.command == "mark":
        return mark(repo)

    return collect(repo, args)


if __name__ == "__main__":
    sys.exit(main())

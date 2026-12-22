"""Behavior of scripts/memory_page.py on small memory folders."""

from __future__ import annotations

import html
import re
import stat
from pathlib import Path

import pytest

import memory_page

DECISIONS = """# Decisions

## Earlier decisions (summary)

2026-01-02: kept the old names (a rename was rejected).

### 2026-03-04: Use **pnpm**, not npm
- **Why:** the lockfile is `pnpm-lock.yaml`.
- **Rejected:** yarn, see [the thread](https://example.com/t?a=1&b=2).

### 2026-05-06: Ship on Fridays
Because we can.
"""

GOTCHAS = """# Gotchas

- **`make up` returns
  early.** Wait for the port.
  Match: `connection refused`
  Added: 2026-02-03
- A trap with no title
  that wraps.
"""


@pytest.fixture
def memory(tmp_path: Path) -> Path:
    """A memory folder with one file of each common kind."""
    folder = tmp_path / "repo" / ".memories"
    (folder / "dream").mkdir(parents=True)
    (folder / "decisions.md").write_text(DECISIONS)
    (folder / "gotchas.md").write_text(GOTCHAS)
    (folder / "current_state.md").write_text(
        "# Current State\n\n## In flight\n- a parser\n\n## Blockers\n"
    )
    (folder / "session_log.md").write_text("- 2026-06-07 | abc | did it\n")

    return folder


def page(folder: Path, state: Path | None = None) -> str:
    """The HTML built for a folder."""
    files = memory_page.read_memories(folder, state or folder)

    return memory_page.render("repo", files)


def shown(markup: str) -> str:
    """The text a reader sees, without markup, style or script."""
    body = re.sub(r"<(style|script)>.*?</\1>", "", markup, flags=re.S)

    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", body)).split())


def entries(text: str, name: str = "notes") -> list[memory_page.Entry]:
    """Every entry in a text, across its sections."""
    return [e for s in memory_page.sections_of(text, name) for e in s.entries]


def test_a_decision_is_one_entry_with_its_date() -> None:
    old, pnpm, fridays = entries(DECISIONS, "decisions")
    assert (old.title, old.date) == ("", "2026-01-02")
    assert pnpm.title == "Use **pnpm**, not npm"
    assert pnpm.date == "2026-03-04"
    assert "yarn" in "\n".join(pnpm.body)
    assert fridays.date == "2026-05-06"


def test_a_gotcha_takes_its_bold_lead_as_title_and_added_as_date() -> None:
    trap, untitled = entries(GOTCHAS, "gotchas")
    assert trap.title == "`make up` returns\nearly."
    assert trap.date == "2026-02-03"
    assert untitled.title == ""
    assert "that wraps." in untitled.body


def test_a_numbered_step_keeps_its_number() -> None:
    first, second = entries("## Next steps\n3. **Ship** it\n4. rest\n")
    assert (first.marker, first.title) == ("3.", "Ship")
    assert (second.marker, second.body) == ("4.", ["rest"])


def test_a_heading_or_bullet_inside_a_fence_starts_nothing() -> None:
    text = "### One\n```\n## not a section\n### nor this\n- nor this\n```\n"
    assert len(entries(text)) == 1


def test_every_word_of_every_file_is_on_the_page(memory: Path) -> None:
    odd = "stray line\n\n| a | b |\n|---|---|\n| cell | x |\n\n#### deep\n"
    odd += "\n- one\n\n  second paragraph\n  - nested\n    1. deeper\n"
    odd += "\n```sh\nunclosed <fence>\n"
    (memory / "odd.md").write_text(odd)
    text = shown(page(memory)).lower()
    for name in ("decisions", "gotchas", "current_state", "odd"):
        source = (memory / f"{name}.md").read_text()
        source = re.sub(r"\(https?://[^)]+\)", "", source).lower()
        missing = {w for w in re.findall(r"\w{3,}", source) if w not in text}
        assert not missing, name


def test_an_empty_section_is_still_shown(memory: Path) -> None:
    assert "Blockers" in shown(page(memory))


def test_memory_text_is_never_markup(memory: Path) -> None:
    attack = '<script>x()</script> "><img src=x onerror=y()>'
    (memory / "evil.md").write_text(
        f"## {attack}\n### {attack}\n- `{attack}` {attack}\n```\n{attack}\n"
        "```\n[a](javascript:alert(1)) "
        '[b](https://e.com/"onmouseover="x)\n'
    )
    (memory / "<b>name.md").write_text(attack)
    markup = page(memory)
    assert markup.count("<script>") == 1
    assert "<img" not in markup
    assert "<b>" not in markup
    assert 'href="javascript' not in markup
    assert '"onmouseover' not in markup
    assert "default-src 'none'" in markup


def test_inline_marks_become_markup() -> None:
    out = memory_page.inline("**a `b**` c** [d](https://e.com/?x=1&y=2)")
    assert out == (
        "<strong>a <code>b**</code> c</strong> "
        '<a href="https://e.com/?x=1&amp;y=2" rel="noreferrer">d</a>'
    )


def test_deep_nesting_does_not_crash() -> None:
    lines = ["- " * 3000 + "end"]
    assert "end" in memory_page.blocks(lines)


def test_files_come_in_reading_order(memory: Path) -> None:
    for name in ("gotchas-archive", "zeta", "dream/2026-01-01"):
        (memory / f"{name}.md").write_text("x\n")
    (memory / "dream" / "2026-02-01.md").write_text("x\n")
    (memory / "dream" / "digests").mkdir()
    (memory / "dream" / "digests" / "s1.md").write_text("private\n")
    names = [m.name for m in memory_page.read_memories(memory, memory)]
    assert names == [
        "current_state",
        "gotchas",
        "decisions",
        "zeta",
        "gotchas-archive",
        "dream/2026-02-01",
        "dream/2026-01-01",
        "session_log",
    ]


def test_decisions_are_newest_first(memory: Path) -> None:
    markup = page(memory)
    assert markup.index("Fridays") < markup.index("pnpm")


def test_a_worktree_shows_the_shared_state(
    memory: Path, tmp_path: Path
) -> None:
    main = tmp_path / "main"
    main.mkdir()
    (main / "current_state.md").write_text("- shared state\n")
    text = shown(page(memory, main))
    assert "shared state" in text
    assert "a parser" not in text
    assert "did it" not in text


def test_a_bad_byte_does_not_stop_the_page(memory: Path) -> None:
    (memory / "bad.md").write_bytes(b"- caf\xe9 \x00 fine\n")
    assert "fine" in shown(page(memory))


def test_main_writes_a_private_page_outside_the_repo(
    memory: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    args = ["--repo", str(memory.parent), "--memory", str(memory)]
    args += ["--state", str(memory)]
    assert memory_page.main(args) == 0
    first = capsys.readouterr().out
    assert memory_page.main(args) == 0
    assert capsys.readouterr().out == first
    path = Path(re.search(r"^PAGE: (.+)$", first, re.M).group(1))
    assert tmp_path / "cache" in path.parents
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert "ENTRIES: 7 from 4 files" in first


def test_current_state_is_open_and_not_named_twice(memory: Path) -> None:
    text = "# Current State\n\n_Last saved: today_\n\n- **Credit:** low\n"
    (memory / "current_state.md").write_text(text)
    markup = page(memory)
    assert "Current State" not in markup
    assert "<em>Last saved: today</em>" in markup
    assert markup.count("<details open>") == 1


def test_a_dated_title_keeps_words_that_follow_the_date() -> None:
    first, second = entries("### 2026-03-04\n### 2026-03-04 (user): x\n")
    assert first.title == "2026-03-04"
    assert (second.title, second.date) == ("(user): x", "2026-03-04")


def test_a_log_line_moves_its_date_out_of_the_text() -> None:
    (entry,) = entries("- 2026-06-07 | abc | did it\n", "session_log")
    assert (entry.date, entry.body) == ("2026-06-07", ["abc | did it"])


def test_reasons_are_labelled() -> None:
    out = memory_page.blocks(
        ["- **Why:** a", "- **Rejected**: b", "- **c** d"]
    )
    assert '<b class="label why">Why</b> a' in out
    assert '<b class="label rejected">Rejected</b> b' in out
    assert "<strong>c</strong> d" in out


def test_match_and_added_go_to_the_foot_of_a_gotcha() -> None:
    text = "- **Trap** fix.\n  Match: `x y`\n  Added: 2026-02-03\n  More.\n"
    (trap,) = entries(text, "gotchas")
    assert trap.body == ["fix.", "More."]
    assert trap.notes == ["Match: `x y`", "Added: 2026-02-03"]
    assert trap.date == "2026-02-03"


def test_a_match_line_inside_a_fence_stays_there() -> None:
    (trap,) = entries("- **T** a\n  ```\n  Match: x\n  ```\n", "gotchas")
    assert trap.notes == []


def test_a_table_is_a_table_only_when_its_rows_agree() -> None:
    good = ["| a | b |", "|---|:-:|", "| `x` | <i> |"]
    out = memory_page.blocks(good)
    assert "<th>a</th><th>b</th>" in out
    assert "<td><code>x</code></td><td>&lt;i&gt;</td>" in out
    ragged = memory_page.blocks([*good, "| only one |"])
    assert "<table>" not in ragged
    assert "only one" in ragged


def test_each_kind_of_file_has_its_own_class(memory: Path) -> None:
    (memory / "gotchas-archive.md").write_text("- old\n")
    markup = page(memory)
    assert markup.count('class="file gotchas') == 2
    assert 'class="file state' in markup


def test_punctuation_after_a_bold_lead_is_dropped() -> None:
    one, two, three = entries("- **A**: b\n- **C**. d\n- **E** .dev/ f\n")
    assert (one.body, two.body, three.body) == (["b"], ["d"], [".dev/ f"])


def test_the_summary_heading_covers_only_the_summary(memory: Path) -> None:
    markup = page(memory)
    summary = markup.index("Earlier decisions (summary)")
    assert markup.index("Fridays") < markup.index("pnpm") < summary
    assert summary < markup.index("kept the old names")


@pytest.mark.parametrize("oldest_first", [True, False])
def test_same_day_decisions_are_newest_first(
    memory: Path, oldest_first: bool
) -> None:
    days = ["2026-01-01: aa", "2026-01-02: bb", "2026-01-02: cc"]
    days = days if oldest_first else days[::-1]
    text = "".join(f"### {day}\n" for day in days)
    (memory / "decisions.md").write_text(text)
    found = re.findall(r"<strong>(aa|bb|cc)</strong>", page(memory))
    assert found == ["cc", "bb", "aa"]

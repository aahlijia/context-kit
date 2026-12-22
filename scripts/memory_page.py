#!/usr/bin/env python3
"""Build one read-only HTML page from a repo's memories, for /browse.

Usage:
    memory_page.py --repo DIR --memory DIR --state DIR

The markdown stays the only source: the page is rebuilt whole on every
run and never read back. It is written under ~/.cache/context-kit/,
outside the repo, so it can't be committed. Memory text can quote
anything, so all of it is escaped and the page may load nothing.

Standard library only. Runs on Python 3.9 (stock macOS python3).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import os
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

DATE = r"\d{4}-\d{2}-\d{2}"
FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
ITEM = re.compile(r"^(\s*)([-*+]|\d{1,3}[.)])\s+(?=\S)")
BOLD_LEAD = re.compile(r"\*\*((?:(?!\n\n).)+?)\*\*", re.S)
CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
LINK = re.compile(r"\[([^\]]+)\]\((https?://[^\s)\x00]+)\)")

LABEL = re.compile(r"\*\*([A-Z][\w ,'-]{0,30})(?::\*\*|\*\*:)\s*")
NOTE = re.compile(r"^\s*(?:Match|Added): \S")
RULE = re.compile(r"^[\s|:-]*-[\s|:-]*$")

STATE_FILES = ("current_state", "session_log")
FIRST = ("current_state", "gotchas", "decisions")
# Deeper lists than this are shown as plain text.
MAX_DEPTH = 8


@dataclass
class Entry:
    """One thing to read: a decision, a gotcha, a step, a paragraph."""

    title: str = ""
    marker: str = ""
    body: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    headed: bool = False
    date: str = ""


@dataclass
class Section:
    """A heading in a memory file and the entries under it."""

    title: str
    entries: list[Entry] = field(default_factory=list)


@dataclass
class Memory:
    """One markdown file, named by its path without the suffix."""

    name: str
    sections: list[Section]

    @property
    def count(self) -> int:
        """How many entries the file holds."""
        return sum(len(s.entries) for s in self.sections)


# --- Reading ----------------------------------------------------------


def fenced(lines: list[str]) -> Iterator[tuple[str, bool]]:
    """Each line, and whether it belongs to a fenced code block."""
    fence = ""
    for line in lines:
        mark = FENCE.match(line)
        if fence:
            yield line, True
            closes = mark and mark[1].startswith(fence)
            if closes and not mark[2].strip():
                fence = ""
        else:
            fence = mark[1] if mark else ""
            yield line, bool(fence)


def dedent(lines: list[str], width: int) -> list[str]:
    """Take up to width leading spaces off each line."""
    return [x[min(width, len(x) - len(x.lstrip())) :] for x in lines]


def split_bullet(entry: Entry) -> None:
    """Move a bullet's marker and bold lead out of its body."""
    mark = ITEM.match(entry.body[0]) if entry.body else None
    if entry.headed or not mark:
        return

    if mark[2][0].isdigit():
        entry.marker = mark[2]
    rest = dedent(entry.body[1:], len(mark[0]))
    text = "\n".join([entry.body[0][len(mark[0]) :], *rest])
    lead = BOLD_LEAD.match(text)
    if lead:
        entry.title = lead[1]
        text = re.sub(r"^[:.](?=\s)", "", text[lead.end() :]).lstrip()
    entry.body = text.split("\n") if text else []


def take_notes(entry: Entry) -> None:
    """Move a gotcha's Match and Added lines out of its text."""
    lines = list(fenced(entry.body))
    entry.notes = [
        x.strip() for x, code in lines if not code and NOTE.match(x)
    ]
    entry.body = [x for x, code in lines if code or not NOTE.match(x)]


def take_date(entry: Entry) -> None:
    """Find the day an entry names, and take it off the front.

    It is left in place when it is the whole title or part of a sentence.
    """
    text = "\n".join(entry.body)
    added = re.search(rf"^Added: ({DATE})", "\n".join(entry.notes), re.M)
    found = (
        re.search(DATE, entry.title) or added or re.match(rf"\s*{DATE}", text)
    )
    if not found:
        return

    entry.date = re.search(DATE, found[0])[0]
    lead = re.match(rf"{DATE}:?\s+(?=\S)", entry.title)
    if lead:
        entry.title = entry.title[lead.end() :]
    elif not entry.title and entry.body:
        entry.body[0] = re.sub(rf"^{DATE} \| ", "", entry.body[0])


def finish(entry: Entry) -> None:
    """Trim a fully read entry and pull out its title, notes and date."""
    while entry.body and not entry.body[-1].strip():
        entry.body.pop()
    split_bullet(entry)
    if not entry.headed:
        take_notes(entry)
    take_date(entry)


def starts_entry(line: str, entry: Entry | None, after_blank: bool) -> bool:
    """Whether a line outside a fence begins an entry of its own."""
    if entry is None or line.startswith("### "):
        return True
    if entry.headed:
        return False
    mark = ITEM.match(line)
    if mark and not mark[1]:
        return True

    return after_blank and not line[0].isspace()


def sections_of(text: str, name: str) -> list[Section]:
    """Split a memory file into sections and entries, losing no line."""
    sections = [Section("")]
    entry: Entry | None = None
    after_blank = in_fence = False
    for line, code in fenced(text.split("\n")):
        inside, in_fence = in_fence and code, code
        heading = None if code else re.match(r"##? +(.+)", line)
        if heading:
            sections.append(Section(heading[1].strip()))
            entry = None
        elif not line.strip():
            if entry:
                entry.body.append(line)
        elif not inside and starts_entry(line, entry, after_blank):
            headed = line.startswith("### ")
            entry = Entry(headed=headed)
            sections[-1].entries.append(entry)
            if headed:
                entry.title = line[4:].strip()
            else:
                entry.body.append(line)
        else:
            entry.body.append(line)
        after_blank = not line.strip()

    # "# Gotchas" at the top of gotchas.md only repeats the file's name.
    for section in sections:
        for found in section.entries:
            finish(found)
        if section.title.lower() == name.replace("_", " ").lower():
            section.title = ""

    return [s for s in sections if s.entries or s.title]


def reading_order(name: str) -> tuple[int, int]:
    """Where a file goes: state, traps, decisions, notes, then history."""
    if name in FIRST:
        return 0, FIRST.index(name)
    if name == "session_log":
        return 4, 0
    if name.startswith("dream"):
        return 3, 0

    return (2, 0) if name.endswith("-archive") else (1, 0)


def memory_files(memory: Path, state: Path) -> dict[str, Path]:
    """Every memory file by name. Dream digests are not memories."""
    found = {}
    for path in memory.rglob("*.md"):
        where = path.relative_to(memory)
        if where.parts[0] == "dream" and len(where.parts) > 2:
            continue
        found[where.with_suffix("").as_posix()] = path

    for name in STATE_FILES:
        found.pop(name, None)
        if (state / f"{name}.md").is_file():
            found[name] = state / f"{name}.md"

    return found


def newest_first(sections: list[Section]) -> list[Section]:
    """Order decisions by day, with folded old ones under their own title.

    /save keeps a "## Earlier decisions (summary)" of plain paragraphs
    above the "###" decisions, which are not part of it.
    """
    ordered = []
    for section in sections:
        headed = [e for e in section.entries if e.headed]
        rest = [e for e in section.entries if not e.headed]
        days = [e.date for e in headed if e.date]
        # Entries of one day keep the file's order: turn it if oldest first.
        if days and days[0] < days[-1]:
            headed.reverse()
        headed.sort(key=lambda e: e.date, reverse=True)
        if section.title.lower().startswith("earlier"):
            ordered += [Section("", headed), Section(section.title, rest)]
        else:
            ordered.append(Section(section.title, rest + headed))

    return [s for s in ordered if s.entries or s.title]


def read_memories(memory: Path, state: Path) -> list[Memory]:
    """Read every memory file, in the order they are worth reading."""
    files = memory_files(memory, state)
    names = sorted(files)
    dreams = [n for n in names if n.startswith("dream/")]
    names = [n for n in names if n not in dreams] + dreams[::-1]
    memories = []
    for name in sorted(names, key=reading_order):
        text = files[name].read_text(encoding="utf-8", errors="replace")
        sections = sections_of(text.replace("\x00", ""), name)
        if name.startswith("decisions"):
            sections = newest_first(sections)
        memories.append(Memory(name, sections))

    return memories


# --- Markdown to HTML -------------------------------------------------


def inline(text: str) -> str:
    """Escape text, then mark up its code spans, links and bold."""
    spans: list[str] = []

    def hold(found: re.Match[str]) -> str:
        spans.append(f"<code>{html.escape(found[2])}</code>")
        return f"\x00{len(spans) - 1}\x00"

    out = html.escape(CODE.sub(hold, text))
    out = LINK.sub(r'<a href="\2" rel="noreferrer">\1</a>', out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out, flags=re.S)

    return re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m[1])], out)


def take_fence(lines: list[str]) -> int:
    """How many lines the code block at the start covers."""
    return next(
        (i for i, (_, code) in enumerate(fenced(lines)) if not code),
        len(lines),
    )


def take_item(lines: list[str]) -> int:
    """How many lines the list item at the start covers."""
    indent = len(ITEM.match(lines[0])[1])
    for i, line in enumerate(lines[1:], 1):
        deeper = len(line) - len(line.lstrip()) > indent
        after_blank = not lines[i - 1].strip()
        if line.strip() and not deeper and (after_blank or ITEM.match(line)):
            return i

    return len(lines)


def take_plain(lines: list[str]) -> int:
    """How many lines the paragraph or table at the start covers."""
    table = lines[0].lstrip().startswith("|")
    for i, line in enumerate(lines[1:], 1):
        other = line.lstrip().startswith("|") != table
        if other or not line.strip() or FENCE.match(line) or ITEM.match(line):
            return i

    return len(lines)


def list_item(lines: list[str], depth: int) -> str:
    """One list item, with whatever is nested in it."""
    mark = ITEM.match(lines[0])
    inner = [lines[0][len(mark[0]) :], *dedent(lines[1:], len(mark[0]))]
    number = mark[2][:-1]
    attrs = f' value="{number}"' if number else ' class="dot"'

    return f"<li{attrs}>{blocks(inner, depth + 1)}</li>"


def table(text: str) -> str:
    """A table, or the text as typed when its rows don't line up."""
    rows = [
        [c.strip() for c in re.split(r"(?<!\\)\|", row.strip().strip("|"))]
        for row in text.split("\n")
    ]
    ruled = len(rows) > 1 and RULE.match(text.split("\n")[1])
    if not ruled or len({len(r) for r in rows}) > 1:
        return f"<pre>{html.escape(text)}</pre>"

    head = "".join(f"<th>{inline(c)}</th>" for c in rows[0])
    body = "".join(
        f"<tr>{''.join(f'<td>{inline(c)}</td>' for c in row)}</tr>"
        for row in rows[2:]
    )

    return f'<div class="scroll"><table><tr>{head}</tr>{body}</table></div>'


def plain(lines: list[str]) -> str:
    """A paragraph, labelled when it opens with one, or a table."""
    text = "\n".join(lines).strip()
    if text.startswith("|"):
        return table(text)
    if re.match(r"#{4,6} ", text):
        return f"<p><strong>{inline(text.lstrip('# '))}</strong></p>"
    if re.fullmatch(r"_[^_].*[^_]_", text, re.S):
        return f"<p><em>{inline(text[1:-1])}</em></p>"

    label = LABEL.match(text)
    if label:
        word = label[1].lower()
        kind = f" {word}" if word in ("why", "rejected") else ""
        rest = inline(text[label.end() :])
        return f'<p><b class="label{kind}">{label[1]}</b> {rest}</p>'

    return f"<p>{inline(text)}</p>"


def blocks(lines: list[str], depth: int = 0) -> str:
    """Render the markdown memories use: code, lists, paragraphs."""
    if depth > MAX_DEPTH:
        return f"<p>{html.escape(' '.join(lines))}</p>"

    out: list[str] = []
    while lines:
        size = 1
        if FENCE.match(lines[0]):
            size = take_fence(lines)
            code = html.escape("\n".join(dedent(lines[:size], 2)))
            out.append(f"<pre>{code}</pre>")
        elif ITEM.match(lines[0]):
            size = take_item(lines)
            out.append(f"<ol>{list_item(lines[:size], depth)}</ol>")
        elif lines[0].strip():
            size = take_plain(lines)
            out.append(plain(lines[:size]))
        lines = lines[size:]

    return "".join(out).replace("</ol><ol>", "")


# --- The page ---------------------------------------------------------

STYLE = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#14161a);
--ink:light-dark(#16181d,#e7e9ee);--soft:light-dark(#5b616e,#a0a7b4);
--line:light-dark(#dfe2e8,#2d323b);--fill:light-dark(#f3f4f7,#1e2229);
--hue:light-dark(#1d4fb8,#8fb4ff);--hit:light-dark(#ffe27a,#6b5300);
--state:light-dark(#1d4fb8,#8fb4ff);--gotchas:light-dark(#a8480a,#ffa66b);
--decisions:light-dark(#0f6b52,#6fd3b3);--dream:light-dark(#7a3aa8,#cfa3f2);
--other:light-dark(#5b616e,#a0a7b4)}
.state{--k:var(--state)}.gotchas{--k:var(--gotchas)}
.decisions{--k:var(--decisions)}.dream{--k:var(--dream)}
.other{--k:var(--other)}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.55 system-ui,sans-serif}
.page{display:grid;grid-template-columns:15rem minmax(0,1fr);gap:2.5rem;
max-width:76rem;margin:auto;padding:0 1.25rem 4rem}
nav{position:sticky;top:0;align-self:start;max-height:100vh;
overflow-y:auto;padding:1.5rem .25rem}
h1{font-size:1.4rem;line-height:1.2;margin:0 0 .25rem;
overflow-wrap:anywhere}
h2{font-size:1.5rem;line-height:1.2;margin:0 0 .5rem;color:var(--k);
overflow-wrap:anywhere}
.file{margin:2.5rem 0 3.5rem;padding-left:1.25rem;
border-left:3px solid var(--k)}
h3{font-size:1rem;color:var(--soft);margin:1.5rem 0 .25rem}
.built,.none{color:var(--soft);font-size:.875rem;margin:0 0 1rem}
fieldset{border:0;margin:0;padding:0}legend{padding:0}
nav label{display:flex;gap:.5rem;padding:.35rem .5rem;border-radius:6px;
cursor:pointer;overflow-wrap:anywhere}
nav label span{margin-left:auto;color:var(--soft)}
nav label::before{content:"";flex:none;width:.6rem;height:.6rem;
margin-top:.5rem;border-radius:50%;background:var(--k,transparent)}
nav label:has(:checked){background:var(--fill);font-weight:600}
nav input{position:absolute;opacity:0}
nav label:has(:focus-visible){outline:2px solid var(--hue)}
.find{position:sticky;top:0;z-index:1;display:flex;flex-wrap:wrap;
gap:.6rem;align-items:center;background:var(--bg);padding:1.25rem 0 .75rem;
border-bottom:1px solid var(--line)}
.find input,.find select,.find button{font:inherit;color:inherit;
background:var(--fill);border:1px solid var(--line);border-radius:6px;
padding:.5rem .7rem}
.find input{flex:1 1 14rem}.find button{cursor:pointer}
#count{flex-basis:100%;color:var(--soft);font-size:.875rem}
:focus-visible{outline:2px solid var(--hue);outline-offset:2px}
article{border-bottom:1px solid var(--line);padding:1rem 0;
max-width:46rem;overflow-wrap:anywhere}
.dated article{display:grid;grid-template-columns:6.5rem minmax(0,1fr);
max-width:52.5rem}
.dated article>div{grid-column:2}
time{color:var(--soft);font-size:.875rem;line-height:1.7rem;
font-variant-numeric:tabular-nums;white-space:nowrap}
summary{cursor:pointer;font-weight:600;line-height:1.45}
summary::marker{color:var(--soft)}
details[open]>summary{margin-bottom:.6rem}
article p{margin:0 0 .6rem}article p:last-child{margin-bottom:0}
ol{margin:0 0 .6rem;padding-left:1.6rem}
li{margin-bottom:.5rem}ol:last-child,li:last-child{margin-bottom:0}
li.dot{list-style:disc}
li:has(>p:first-child>.label){list-style:none;margin-left:-1.6rem}
.label{display:inline-block;margin-right:.25rem;padding:0 .5rem;
border-radius:4px;background:var(--fill);color:var(--soft);
font-size:.8125rem;line-height:1.5rem}
.why{color:var(--decisions)}.rejected{color:var(--gotchas)}
.notes{color:var(--soft);font-size:.875rem;margin-top:.6rem}
.scroll{overflow-x:auto;margin-bottom:.6rem}
table{border-collapse:collapse;font-size:.9375rem;overflow-wrap:normal}
th,td{text-align:left;vertical-align:top;padding:.35rem .75rem .35rem 0;
border-bottom:1px solid var(--line)}
::highlight(found){background:var(--hit);color:var(--ink)}
code,pre{font:.875em/1.5 ui-monospace,Menlo,monospace;
background:var(--fill);border-radius:4px}
code{padding:.1em .3em}pre{padding:.75rem;overflow-x:auto}
a{color:var(--hue)}[hidden]{display:none!important}
@media(max-width:760px){.page{display:block}
nav{position:static;max-height:none;padding-bottom:0}
fieldset{display:flex;flex-wrap:wrap}
.file{padding-left:.9rem}.dated article{display:block}}
"""

SCRIPT = """
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
const items=$$('article').map(el=>({el,text:el.textContent.toLowerCase(),
 file:el.closest('.file').id,fold:el.querySelector('details')}));
for(const i of items)i.start=i.fold&&i.fold.open;
const since=days=>{const d=new Date();d.setDate(d.getDate()-days);
 return [d.getFullYear(),d.getMonth()+1,d.getDate()]
  .map(n=>String(n).padStart(2,'0')).join('-')};
let searched=false;
const marks=window.Highlight&&CSS.highlights?new Highlight():null;
if(marks)CSS.highlights.set('found',marks);
function mark(el,words){
 const walk=document.createTreeWalker(el,NodeFilter.SHOW_TEXT);
 while(walk.nextNode()){
  const node=walk.currentNode,text=node.data.toLowerCase();
  if(text.length!==node.length)continue;
  for(const w of words)for(let at=text.indexOf(w);at>=0;
   at=text.indexOf(w,at+w.length)){
   const r=new Range();r.setStart(node,at);r.setEnd(node,at+w.length);
   marks.add(r);
  }
 }
}
function show(){
 const words=$('#q').value.toLowerCase().split(/\\s+/).filter(Boolean);
 const file=$('nav input:checked').value,days=$('#age').value;
 const from=days&&since(+days);
 const long=words.filter(w=>w.length>1);
 let n=0;
 if(marks)marks.clear();
 for(const i of items){
  const hit=(!file||i.file===file)&&(!from||i.el.dataset.date>=from)
   &&words.every(w=>i.text.includes(w));
  i.el.hidden=!hit;n+=hit;
  if(hit&&marks&&long.length)mark(i.el,long);
  if(i.fold&&(words.length||searched))i.fold.open=words.length?hit:i.start;
 }
 searched=words.length>0;
 const some=words.length||from;
 for(const s of $$('.part'))
  s.hidden=some&&!s.querySelector('article:not([hidden])');
 for(const f of $$('.file'))
  f.hidden=(file&&f.id!==file)||(some&&!f.querySelector('.part:not([hidden])'));
 $('#count').textContent=n+' of '+items.length+' entries'
  +(from?', undated ones left out':'');
}
$('#q').addEventListener('input',show);
$('#age').addEventListener('change',show);
$('nav').addEventListener('change',()=>{show();scrollTo(0,0)});
$('#all').addEventListener('click',()=>{
 const folds=items.filter(i=>i.fold&&!i.el.hidden).map(i=>i.fold);
 const open=folds.some(f=>!f.open);for(const f of folds)f.open=open;
});
show();
"""


def kind_of(name: str) -> str:
    """The class that gives a file its colour."""
    if name == "current_state":
        return "state"
    kinds = ("gotchas", "decisions", "dream")

    return next((k for k in kinds if name.startswith(k)), "other")


def article(entry: Entry, unfold: bool) -> str:
    """One entry: folded under its title, or in full without one."""
    body = blocks(entry.body)
    if entry.notes:
        notes = " &middot; ".join(inline(n) for n in entry.notes)
        body += f'<p class="notes">{notes}</p>'
    marker = html.escape(entry.marker + " ") if entry.marker else ""
    if not entry.title:
        number = entry.marker[:-1]
        inner = (
            f'<ol><li value="{number}">{body}</li></ol>' if marker else body
        )
    elif body:
        inner = (
            f"<details{' open' if unfold else ''}><summary>{marker}"
            f"{inline(entry.title)}</summary>{body}</details>"
        )
    else:
        inner = f"{marker}<strong>{inline(entry.title)}</strong>"
    stamp = f"<time>{entry.date}</time>" if entry.date else ""

    return (
        f'<article data-date="{entry.date}">{stamp}'
        f"<div>{inner}</div></article>"
    )


def file_block(number: int, memory: Memory) -> str:
    """One memory file: its heading, then its sections."""
    parts = []
    unfold = memory.name == "current_state"
    for section in memory.sections:
        title = f"<h3>{inline(section.title)}</h3>" if section.title else ""
        found = "".join(article(e, unfold) for e in section.entries)
        parts.append(f'<div class="part">{title}{found}</div>')
    name = html.escape(memory.name.replace("_", " "))
    dated = any(e.date for s in memory.sections for e in s.entries)
    kind = kind_of(memory.name) + (" dated" if dated else "")

    return (
        f'<section class="file {kind}" id="f{number}"><h2>{name}</h2>'
        f"{''.join(parts)}</section>"
    )


def choice(value: str, name: str, count: int) -> str:
    """One radio button in the file list."""
    checked = "" if value else " checked"
    kind = f' class="{kind_of(name)}"' if value else ""
    label = html.escape(name.replace("_", " "))

    return (
        f'<label{kind}><input type="radio" name="file" value="{value}"'
        f"{checked}>{label} <span>{count}</span></label>"
    )


def render(repo: str, memories: list[Memory]) -> str:
    """The whole page, with nothing to load from anywhere."""
    digest = hashlib.sha256(SCRIPT.encode()).digest()
    policy = (
        "default-src 'none'; style-src 'unsafe-inline'; "
        f"script-src 'sha256-{base64.b64encode(digest).decode()}'"
    )
    total = sum(m.count for m in memories)
    files = [choice("", "Everything", total)]
    files += [choice(f"f{i}", m.name, m.count) for i, m in enumerate(memories)]
    body = "".join(file_block(i, m) for i, m in enumerate(memories))
    built = datetime.now().strftime("%Y-%m-%d %H:%M")
    name = html.escape(repo)

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<meta name="viewport" content="width=device-width">
<title>{name} memories</title><style>{STYLE}</style></head>
<body><div class="page"><nav><h1>{name}</h1>
<p class="built">Built {built} from the files in .memories. Run /browse
again to refresh.</p>
<fieldset><legend>Files</legend>{"".join(files)}</fieldset></nav>
<main><div class="find">
<input id="q" type="search" aria-label="Search memories"
placeholder="Search memories" autofocus>
<select id="age" aria-label="Date"><option value="">Any date</option>
<option value="7">Last 7 days</option><option value="30">Last 30 days</option>
<option value="90">Last 90 days</option></select>
<button id="all" type="button">Open or close all</button>
<div id="count" role="status"></div></div>
{body}</main></div><script>{SCRIPT}</script></body></html>
"""


def page_path(repo: Path) -> Path:
    """Where a repo's page goes: the same place every time."""
    cache = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    key = hashlib.sha256(str(repo).encode()).hexdigest()[:8]
    name = re.sub(r"[^\w.-]", "-", repo.name)

    return Path(cache) / "context-kit" / "browse" / f"{name}-{key}.html"


def write_private(path: Path, text: str) -> None:
    """Replace a file in one step, readable only by its owner."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    draft = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    draft.touch(mode=0o600)
    draft.write_text(text, encoding="utf-8")
    draft.replace(path)


def main(argv: list[str] | None = None) -> int:
    """Build the page and print where it is."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for name in ("--repo", "--memory", "--state"):
        parser.add_argument(name, type=Path, required=True)
    args = parser.parse_args(argv)

    memories = read_memories(args.memory, args.state)
    path = page_path(args.repo.resolve())
    write_private(path, render(args.repo.resolve().name, memories))
    total = sum(m.count for m in memories)
    print(f"PAGE: {path}")
    print(f"ENTRIES: {total} from {len(memories)} files")

    return 0


if __name__ == "__main__":
    sys.exit(main())

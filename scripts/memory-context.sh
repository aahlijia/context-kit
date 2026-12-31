#!/usr/bin/env bash
# Gather project-memory context in one pass, so /load, /save and the
# SessionStart hook never spend model round trips on ls/cat/git.
#
# Usage: memory-context.sh digest [--nudge] [--short]|load|save|log ID SUMMARY|
#        write NAME|append NAME|promote DRAFT NAME|audit|homes|subagent|recall|
#        browse [--no-open]
#   digest  short brief for the SessionStart hook (silent when no memory);
#           --nudge adds one line when sessions have piled up since /dream;
#           --short prints only freshness and warnings, for resume and
#           compaction, where the conversation already holds the rest
#   load    metadata plus the core memories, for /load
#   save    metadata, git state and the current_state /save rewrites
#   log     put "- DATE | HEAD | session ID | SUMMARY" first in session_log,
#           keeping the newest 10
#   write   replace .memories/NAME.md with stdin
#   append  add stdin to the end of .memories/NAME.md
#   promote move .memories/DRAFT.md over NAME.md, for a rewrite sent in
#           parts (one Bash command over ~10 KB always needs approval)
#   audit   where this repo's context lives today, for /setup
#   homes   the table of which kind of fact lives where
#   subagent gotcha titles as SubagentStart hook JSON (silent when none):
#           subagents never see the SessionStart digest
#   recall  read a PostToolUseFailure event on stdin and reply with each
#           gotcha whose "Match: `text`" line appears at the end of its error
#   browse  build the read-only HTML page of every memory and open it
#
# Plain bash 3.2 (stock macOS). Never fails loudly: a hook that errors
# would only add noise to every session.

set -u

mode="${1:-load}"
nudge=0
short=0
open_page=1
for arg in "${@:2}"; do
    case "$arg" in
        --nudge) nudge=1 ;;
        --short) short=1 ;;
        --no-open) open_page=0 ;;
    esac
done
here="$(cd "$(dirname "$0")" 2>/dev/null && pwd)"
cd "${CLAUDE_PROJECT_DIR:-$PWD}" 2>/dev/null || exit 0

in_git=0
git rev-parse --git-dir >/dev/null 2>&1 && in_git=1
repo="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"

# The main checkout, when this is a linked worktree of one. Not a
# submodule or a worktree of a bare repo: neither has a main checkout.
main=""
common="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)"
case "$common" in
    */.git) [ "${common%/.git}" -ef "$repo" ] || main="${common%/.git}" ;;
esac

# Where recall records each gotcha it showed, as "DATE<tab>TITLE" under a
# "# since DATE" line: git's own folder, so it is never tracked and every
# worktree shares it. Empty outside git.
hit_log=""
case "$common" in /*) hit_log="$common/context-kit/recall_hits" ;; esac

# /dream keeps its reports and digests in .memories/dream/, and a rejected
# proposal creates .memories/dream-steering.md. Neither is a memory.
has_memories() {
    [ -n "$(find "$1" -name '*.md' -not -path "$1/dream/*" -not -name dream-steering.md 2>/dev/null | head -1)" ]
}

# Where memories live: .memories/, or the legacy Serena folder. An empty
# folder doesn't count (Serena creates .serena/memories/ on activation).
dir=""
legacy=0
if has_memories "$repo/.memories"; then
    dir="$repo/.memories"
elif [ -n "$main" ] && has_memories "$main/.memories"; then
    dir="$main/.memories"
elif has_memories "$repo/.serena/memories"; then
    dir="$repo/.serena/memories"
    legacy=1
fi

# Where current_state.md and session_log.md live. git ignores both, so a
# worktree has no copy and loses any it writes when it is removed: every
# worktree shares the main checkout's, as Claude Code does with auto memory.
state_dir="$dir"
if [ -n "$main" ] && [ "$legacy" -eq 0 ]; then state_dir="$main/.memories"; fi

# A worktree with no memory checked out (git ignores .memories/, or nothing
# is committed yet) reads and writes every memory in the main checkout.
shared=""
if [ -n "$main" ] && [ "$dir" = "$main/.memories" ]; then
    shared=" (main checkout: none is checked out in this worktree, so read and write every memory there)"
fi

# Top session_log entry: "- DATE | SHA | session ID | summary".
# Every awk over a file the model or user wrote runs with LC_ALL=C: under a
# UTF-8 locale macOS awk dies on an invalid byte. The markers are ASCII.
last_line=""
[ -n "$state_dir" ] && last_line="$(grep -m1 '^- ' "$state_dir/session_log.md" 2>/dev/null)"
last_date="$(printf '%s' "$last_line" | LC_ALL=C awk -F' [|] ' '{sub(/^- /, "", $1); print $1}')"
last_sha="$(printf '%s' "$last_line" | LC_ALL=C awk -F' [|] ' '{print $2}' | tr -d ' ')"

freshness() {
    if [ "$in_git" -eq 0 ] || [ -z "$last_sha" ] || [ "$last_sha" = "n/a" ]; then
        echo "no saved HEAD to compare"
    elif ! git cat-file -e "$last_sha^{commit}" 2>/dev/null; then
        echo "saved HEAD $last_sha is not in history (rebased or force-pushed?)"
    elif ! git merge-base --is-ancestor "$last_sha" HEAD 2>/dev/null; then
        echo "saved HEAD $last_sha is not an ancestor of HEAD (other branch or rewritten history)"
    else
        n="$(git rev-list --count "$last_sha..HEAD")"
        if [ "$n" -eq 0 ]; then echo "up to date"; else echo "$n commits since last save"; fi
    fi
}

# One line once 20 or more commits are newer than the last save: a
# digest repeated after every compaction otherwise shows a stale state.
save_nudge() {
    case "$(freshness)" in
        *"commits since"*)
            n="$(git rev-list --count "$last_sha..HEAD")"
            if [ "$n" -ge 20 ]; then
                echo "$n commits since the last save: run /save to bring the memory up to date."
            fi ;;
    esac
}

# Tracked memory with uncommitted changes, and stashes holding memory.
# /save never commits, so a stash or a branch switch can carry it off
# unseen. shortcut: a stash's untracked part (stash -u, ^3) isn't checked;
# tracked memory is what got lost in practice.
memory_git_notes() {
    [ "$in_git" -eq 1 ] && [ -n "$dir" ] && [ "$legacy" -eq 0 ] || return 0
    dirty="$(git -C "$dir" status --porcelain --untracked-files=no -- . 2>/dev/null |
        sed 's|.*/||' | sort -u | tr '\n' ' ' | sed 's/ $//')"
    if [ -n "$dirty" ]; then
        case "$dirty" in
            *" "*) echo "UNCOMMITTED MEMORY: $dirty (git tracks them; /save never commits)" ;;
            *) echo "UNCOMMITTED MEMORY: $dirty (git tracks it; /save never commits)" ;;
        esac
    fi
    git -C "$dir" stash list --format='%gd' 2>/dev/null | head -50 | while read -r ref; do
        if [ -n "$(git -C "$dir" diff --name-only "$ref^1" "$ref" -- . 2>/dev/null)" ]; then
            echo "STASHED MEMORY: $ref holds .memories changes (see: git diff '$ref^1' '$ref' -- .memories)"
        fi
    done
}

commits_since() {
    case "$(freshness)" in
        *"commits since"*) git log --oneline -n "$1" "$last_sha..HEAD" | sed 's/^/  /' ;;
    esac
}

# Body of one "## Heading" section of a memory file, blank lines dropped.
section() {
    LC_ALL=C awk -v h="## $2" 'index($0, h) == 1 {f = 1; next} /^## /{f = 0} f && NF' "$1" 2>/dev/null
}

# Newest ECC /save-session handoff, if it's dated after the last save.
newer_handoff() {
    if [ -n "$common" ]; then
        project="$(basename "$(dirname "$common")")"
    else
        project="$(basename "$PWD")"
    fi
    newest="$(ls -t "$HOME/.claude/session-data/$project"/*.tmp 2>/dev/null | head -1)"
    [ -z "$newest" ] && return
    file_date="$(basename "$newest" | cut -c1-10)"
    if [ -z "$last_date" ] || [ "$file_date" \> "$last_date" ]; then
        echo "$newest"
    fi
}

# One line of purpose, so /load never has to Read CLAUDE.md or the README
# just to label the brief: the first line that isn't blank, a heading, an
# import, a quote or HTML.
purpose() {
    for f in "$repo/CLAUDE.md" "$repo/.claude/CLAUDE.md" "$repo/README.md"; do
        line="$(grep -v -m1 -e '^#' -e '^[[:space:]]*$' -e '^@' -e '^>' -e '^[[:space:]]*<' "$f" 2>/dev/null | cut -c1-160)"
        if [ -n "$line" ]; then echo "$line"; return; fi
    done
}

# Gotcha titles with their line numbers, so /load costs a few hundred bytes
# per trap instead of the whole file; the body is one sed -n away.
gotcha_titles() {
    [ -f "$dir/gotchas.md" ] || return
    echo
    echo "=== gotchas.md (titles; read one with sed -n 'N,Np' ${dir#"$repo"/}/gotchas.md) ==="
    titles | LC_ALL=C awk -F '\t' '{print $1 ": " $2}'
}

# "LINE<tab>TITLE" for each gotcha: the bold lead, or the first 100 bytes.
# shortcut: substr counts bytes, so an untitled gotcha's 100-byte cut can
# split a character; cut with sed like clip() if that ever shows up.
titles() {
    LC_ALL=C awk '/^- /{t = $0; if (match(t, /\*\*[^*]+\*\*/)) t = substr(t, RSTART + 2, RLENGTH - 4); else t = substr(t, 3, 100); gsub(/\t/, " ", t); print NR "\t" t}' "$dir/gotchas.md"
}

# Subagents start without the digest, and most failed tool calls happen in
# them. Hand each one the gotcha titles, as many as fit in 3,000 bytes:
# enough for most files at the fold limit of 30.
subagent_gotchas() {
    [ -n "$dir" ] && [ -f "$dir/gotchas.md" ] || exit 0
    file="${dir#"$repo"/}/gotchas.md"
    list="$(titles | LC_ALL=C awk -F '\t' -v file="$file" '
        { line = "- " $2; if (!more && used + length(line) < 3000) { print line; used += length(line) + 1 } else more++ }
        END { if (more) print more " more in " file }')"
    [ -z "$list" ] && exit 0
    hook_reply SubagentStart "[context-kit] Known traps in this repo (details in $file):
$list"
}

# The date n days ago, with BSD date (macOS) or GNU date (Linux).
days_ago() {
    date -v-"$1"d +%Y-%m-%d 2>/dev/null || date -d "$1 days ago" +%Y-%m-%d
}

# The recall log's first line says when recording began, so a trap that
# never fired can be told from one nobody watched.
start_hit_log() {
    [ -n "$hit_log" ] && [ ! -f "$hit_log" ] || return 0
    mkdir -p "$(dirname "$hit_log")" 2>/dev/null &&
        echo "# since $(date +%Y-%m-%d)" > "$hit_log" 2>/dev/null
}

# A gotcha's title as titles() prints it, from its first line, in awk.
TITLE_OF='function title_of(b,   t, i) {
    t = b; i = index(t, "\n"); if (i) t = substr(t, 1, i - 1)
    if (match(t, /\*\*[^*]+\*\*/)) t = substr(t, RSTART + 2, RLENGTH - 4)
    else t = substr(t, 3, 100)
    gsub(/\t/, " ", t)
    return t
}'

# Before a fold: which traps recall showed on a failure in the last 30
# days (keep them) and which have a Match line no failure hit in 30 days
# of recording (fold them first). shortcut: hits are keyed by title, so a
# trap renamed in a fold starts over; key by Match text if that bites.
fold_evidence() {
    if [ -z "$hit_log" ] || [ ! -s "$hit_log" ]; then
        echo "No recall log yet, so nothing shows which traps still bite: judge each one."
        return
    fi
    LC_ALL=C awk -v cutoff="$(days_ago 30)" "$TITLE_OF"'
        function done() {
            if (t == "") return
            if (t in n) bite = bite "  - " t " (" n[t] (n[t] == 1 ? " time" : " times") ", last " last[t] ")\n"
            else if (m && (added != "" ? added : start) <= cutoff) quiet = quiet "  - " t "\n"
            t = ""; m = 0; added = ""
        }
        FNR == NR {
            if (index($0, "# since ") == 1) { start = substr($0, 9, 10); next }
            tab = index($0, "\t"); d = substr($0, 1, tab - 1); k = substr($0, tab + 1)
            if (tab && d > cutoff) { n[k]++; if (d > last[k]) last[k] = d }
            next
        }
        /^- / { done(); t = title_of($0); have[t] = 1; next }
        t != "" && /^[[:space:]]+Match:/ { m = 1; next }
        t != "" && /^[[:space:]]+Added:/ { added = $2; next }
        t != "" && /^[[:space:]]/ { next }
        { done() }
        END {
            done()
            if (bite != "") printf "STILL BITING (shown on a failed tool call in the last 30 days; keep these):\n%s", bite
            if (quiet != "") printf "QUIET (a Match line, but no failure matched it in 30 days; fold these first):\n%s", quiet
            for (k in n) if (!(k in have)) gone = gone "  - " k " (" n[k] (n[k] == 1 ? " time" : " times") ", last " last[k] ")\n"
            if (gone != "") printf "ARCHIVED BUT BITING (fired in the last 30 days, not in gotchas.md; move it back):\n%s", gone
        }
    ' "$hit_log" "$dir/gotchas.md"
}

# A hook's JSON reply: plain stdout is ignored for these events.
hook_reply() {
    ctx="$2"
    ctx="${ctx//\\/\\\\}"
    ctx="${ctx//\"/\\\"}"
    ctx="${ctx//$'\r'/}"
    ctx="${ctx//$'\t'/ }"
    ctx="${ctx//$'\n'/\\n}"
    printf '{"hookSpecificOutput":{"hookEventName":"%s","additionalContext":"%s"}}\n' "$1" "$ctx"
}

# The gotchas, archived ones included, whose Match line names text found
# in a failed tool call's error. Both sides stay JSON-escaped: the error is
# cut from the raw event, and each Match text is escaped the same way.
# Only the error's last 1,000 bytes count, and output that shows a gotcha is
# skipped: a command that prints a file and then fails is not the trap.
# shortcut: an error with more output after it than that is missed.
recall() {
    [ -n "$dir" ] || exit 0
    set -- "$dir"/gotchas*.md
    [ -f "$1" ] || exit 0
    start_hit_log
    writable="$hit_log"
    [ -w "$hit_log" ] || writable=""
    hits="$(LC_ALL=C awk -v hitlog="$writable" -v today="$(date +%Y-%m-%d)" "$TITLE_OF"'
        function jesc(t,   o, i, c) {
            o = ""
            for (i = 1; i <= length(t); i++) {
                c = substr(t, i, 1)
                o = o ((c == "\\" || c == "\"") ? "\\" c : c)
            }
            return o
        }
        # The "error" value of the event, still escaped; a key quoted
        # inside another string is preceded by a backslash and skipped.
        function error_of(raw,   rest, at, v, i, c) {
            rest = raw
            while (match(rest, /"error": *"/)) {
                at = RSTART
                if (at == 1 || substr(rest, at - 1, 1) != "\\") {
                    rest = substr(rest, at + RLENGTH)
                    v = ""
                    for (i = 1; i <= length(rest); i++) {
                        c = substr(rest, i, 1)
                        if (c == "\\") { v = v substr(rest, i, 2); i++ }
                        else if (c == "\"") return v
                        else v = v c
                    }
                    return v
                }
                rest = substr(rest, at + RLENGTH)
            }
            return ""
        }
        # The part of an error worth searching, "" when it shows a gotcha.
        function failed_part(e) {
            if (e ~ /gotchas[A-Za-z0-9_-]*\.md|Match: *`/) return ""
            return length(e) > 1000 ? substr(e, length(e) - 999) : e
        }
        function flush() {
            if (body != "" && hit && shown < 3) {
                print substr(body, 1, 800); shown++
                if (hitlog != "") print today "\t" title_of(body) >> hitlog
            }
            body = ""; hit = 0
        }
        FILENAME == "-" { raw = raw $0; next }
        FNR == 1 { flush(); if (err == "") err = failed_part(error_of(raw)); if (err == "") exit }
        /^- / { flush(); body = $0; next }
        body != "" && /^[[:space:]]+Match:/ {
            line = $0
            while (match(line, /`[^`]+`/)) {
                if (index(err, jesc(substr(line, RSTART + 1, RLENGTH - 2)))) hit = 1
                line = substr(line, RSTART + RLENGTH)
            }
            next
        }
        body != "" && /^[[:space:]]/ { body = body "\n" $0; next }
        { flush() }
        END { flush() }
    ' - "$@")"
    [ -n "$hits" ] || exit 0
    if [ -f "$hit_log" ] && [ "$(wc -l < "$hit_log")" -gt 2000 ]; then
        { sed -n 1p "$hit_log"; tail -n 1000 "$hit_log"; } > "$hit_log.new" &&
            mv "$hit_log.new" "$hit_log"
    fi
    hook_reply PostToolUseFailure "[context-kit] This failure matches a known gotcha in ${dir#"$repo"/}/:
$hits"
}

show() {
    [ -f "$state_dir/$1" ] || return
    echo
    echo "=== $1 ==="
    cat "$state_dir/$1"
}

header() {
    echo "REPO: $repo"
    if [ -z "$dir" ]; then
        echo "MEMORY: none"
    elif [ "$legacy" -eq 1 ]; then
        echo "MEMORY: $dir (legacy Serena, read-only until /save migrates it)"
    else
        echo "MEMORY: $dir$shared"
    fi
    if [ -n "$state_dir" ] && [ "$state_dir" != "$dir" ]; then
        echo "STATE: $state_dir (linked worktree: current_state.md and session_log.md are kept in the main checkout)"
    fi
    if [ -n "$dir" ]; then
        echo "FILES:"
        (cd "$dir" && find . -name '*.md' -not -path './dream/*' | sed 's|^\./||' | sort | while read -r f; do
            echo "  $f ($(wc -l < "$f" | tr -d ' ') lines)"
        done)
    fi
    echo "LAST SAVE: ${last_date:-never} | HEAD ${last_sha:-n/a} | $(freshness)"
    memory_git_notes
}

# Cut a line past 200 characters: the digest loads in every session and
# after every compaction, and /load shows the whole line.
# BSD sed stops at an invalid byte, so then the lines print uncut.
# shortcut: without the en_US.UTF-8 locale sed counts bytes and may split a
# character, add a fallback if this ever runs outside macOS.
clip() {
    whole="$(cat)"
    if cut="$(printf '%s\n' "$whole" | LC_ALL=en_US.UTF-8 sed 's/^\(.\{200\}\).\{1,\}$/\1…/' 2>/dev/null)"; then
        printf '%s\n' "$cut"
    else
        printf '%s\n' "$whole"
    fi
}

digest() {
    [ -z "$dir" ] && exit 0
    start_hit_log
    if [ "$short" -eq 1 ]; then
        echo "[context-kit] Memory in ${dir#"$repo"/}/. Last /save: ${last_date:-never} ($(freshness)). /load restores it."
        save_nudge
        memory_git_notes
        return
    fi
    state="$state_dir/current_state.md"
    echo "[context-kit] Project memory for this repo is in ${dir#"$repo"/}/"
    [ -n "$shared" ] && echo "That is the main checkout's: none is checked out in this worktree."
    echo "Last /save: ${last_date:-never} ($(freshness))."
    save_nudge
    memory_git_notes
    inflight="$(section "$state" "In flight" | head -6 | clip)"
    next="$(section "$state" "Next steps" | head -8 | clip)"
    blockers="$(section "$state" "Blockers" | head -5 | clip)"
    [ -n "$inflight" ] && printf 'In flight:\n%s\n' "$inflight"
    [ -n "$next" ] && printf 'Next steps:\n%s\n' "$next"
    [ -n "$blockers" ] && printf 'Blockers / open questions:\n%s\n' "$blockers"
    if [ "$legacy" -eq 1 ]; then
        echo "These are legacy Serena memories: /load reads them, the next /save migrates them to .memories/."
    fi
    echo "/load adds gotchas, commits since the last save, and decisions by topic."
    [ "$nudge" -eq 1 ] && dream_nudge
}

# One line once ten or more sessions are newer than the last /dream.
# Transcripts are deleted after a retention period, so the evidence
# does not wait forever.
dream_nudge() {
    marker="$repo/.memories/dream/last_run"
    n=0
    for f in "$(project_dir)"/*.jsonl; do
        [ -e "$f" ] || continue
        if [ ! -f "$marker" ] || [ "$f" -nt "$marker" ]; then n=$((n + 1)); fi
    done
    if [ "$n" -ge 10 ]; then
        echo "$n sessions here have not been through /dream (/context-kit:dream turns what went wrong in them into proposed fixes)."
    fi
}

load() {
    header
    p="$(purpose)"
    [ -n "$p" ] && echo "PURPOSE: $p"
    commits_since 10
    handoff="$(newer_handoff)"
    [ -n "$handoff" ] && echo "NEWER HANDOFF: $handoff (run /resume-session for detail)"
    [ -z "$dir" ] && return
    show current_state.md
    gotcha_titles
    if [ -f "$state_dir/session_log.md" ]; then
        echo
        echo "=== session_log.md (top 3) ==="
        grep '^- ' "$state_dir/session_log.md" | head -3
    fi
}

save() {
    header
    if [ -z "$dir" ]; then
        echo "STATUS: first save (create .memories/)"
    elif [ "$legacy" -eq 1 ]; then
        echo "STATUS: migrate (legacy Serena memories, no .memories/ yet)"
    else
        echo "STATUS: existing"
    fi
    if [ "$in_git" -eq 1 ]; then
        echo "HEAD: $(git rev-parse --short HEAD 2>/dev/null || echo none) on $(git branch --show-current 2>/dev/null)"
        echo "COMMITS SINCE LAST SAVE:"
        commits_since 20
        case "$(freshness)" in
            *"commits since"*)
                echo "FILES CHANGED SINCE LAST SAVE:"
                git diff --stat=100 "$last_sha..HEAD" | tail -25 | sed 's/^/  /' ;;
        esac
        echo "GIT STATUS:"
        git status --short | head -30 | sed 's/^/  /'
    else
        echo "HEAD: n/a (not a git repo)"
    fi
    if [ -n "$dir" ] && [ "$legacy" -eq 0 ]; then
        echo "DECISION HEADINGS:"
        grep '^### ' "$dir/decisions.md" 2>/dev/null | sed 's/^/  /'
        n="$(grep -c '^### ' "$dir/decisions.md" 2>/dev/null)"
        if [ "${n:-0}" -gt 40 ]; then
            echo "FOLD: $n decisions, past 40. Fold the oldest into the \`## Earlier decisions (summary)\` paragraph at the top."
        fi
        g="$(grep -c '^- ' "$dir/gotchas.md" 2>/dev/null)"
        echo "GOTCHAS: ${g:-0} bullets"
        if [ "${g:-0}" -gt 30 ]; then
            echo "FOLD: $g gotchas, past 30. Merge related traps and drop the ones this repo no longer hits."
            fold_evidence
        fi
        show current_state.md
    fi
}

# The model would otherwise read the whole log and write it back as output
# tokens just to add one line. Lives where state does: the main checkout.
log_entry() {
    if [ -z "${3:-}" ]; then
        echo "log: usage: memory-context.sh log SESSION_ID SUMMARY"
        return
    fi
    target="${main:-$repo}/.memories"
    memory_folder "$target" || return
    sha="$(git rev-parse --short HEAD 2>/dev/null || echo n/a)"
    entry="- $(date +%Y-%m-%d) | $sha | session $2 | $(printf '%s' "$3" | tr '\n' ' ')"
    { echo "$entry"; grep '^- ' "$target/session_log.md" 2>/dev/null | head -9; } > "$target/session_log.md.new" &&
        mv "$target/session_log.md.new" "$target/session_log.md" &&
        echo "LOGGED: $entry"
}

# Makes a memory folder. A new one gets the .gitignore a first save
# needs, so /save never has to write it with Edit.
memory_folder() {
    [ -d "$1" ] && return
    mkdir -p "$1" 2>/dev/null || return
    printf 'current_state.md\nsession_log.md\n' > "$1/.gitignore"
}

# /save writes through here because a shell redirection (cat > file) needs
# approval outside auto mode, while a heredoc into this script matches the
# skill's allowed-tools. current_state lives where log_entry writes.
memory_file() {
    case "$1" in
        current_state) echo "${main:-$repo}/.memories/$1.md" ;;
        *) if [ -n "$dir" ] && [ "$legacy" -eq 0 ]; then
               echo "$dir/$1.md"
           else
               echo "$repo/.memories/$1.md"
           fi ;;
    esac
}

# A plain memory name: letters, digits, _ and -, so no path tricks.
plain_name() {
    case "${1:-}" in
        '' | *[!A-Za-z0-9_-]*) return 1 ;;
    esac
}

# "(old -> new lines)" for replacing $1 with $2, so a rewrite that
# drops an entry shows it.
line_change() {
    before="$(cat "$1" 2>/dev/null | wc -l | tr -d ' ')"
    echo "($before -> $(wc -l < "$2" | tr -d ' ') lines)"
}

# Each new gotcha on stdin gets an "Added: DATE" line unless it has one,
# so a fold can tell a quiet old trap from one too new to have fired.
date_new_gotchas() {
    LC_ALL=C awk -v stamp="  Added: $(date +%Y-%m-%d)" '
        function end() { if (open && !dated) print stamp; open = 0; dated = 0 }
        /^- / { end(); open = 1; print; next }
        open && /^[[:space:]]+Added:/ { dated = 1 }
        open && /^[[:space:]]/ { print; next }
        { end(); print }
        END { end() }'
}

# Mode is write (replace) or append. Empty input changes nothing, so a
# call without its heredoc can't wipe a memory.
write_memory() {
    if ! plain_name "${2:-}"; then
        echo "$1: usage: memory-context.sh $1 NAME <<'EOF' (NAME like gotchas, no .md)"
        return
    fi
    file="$(memory_file "$2")"
    memory_folder "$(dirname "$file")" || return
    if [ "$1" = append ] && [ "$2" = gotchas ]; then
        date_new_gotchas > "$file.new" 2>/dev/null
    else
        cat > "$file.new" 2>/dev/null
    fi
    if [ ! -s "$file.new" ]; then
        rm -f "$file.new"
        echo "$1: no input, $file left as it was"
        return
    fi
    if [ "$1" = write ]; then
        change="$(line_change "$file" "$file.new")"
        mv "$file.new" "$file" && echo "WROTE: $file $change"
    else
        cat "$file.new" >> "$file" && rm -f "$file.new" && echo "APPENDED: $file"
    fi
}

# The live memory is replaced in one mv, so a save that stops halfway
# through its parts leaves a stray draft, never a cut-down memory.
promote_draft() {
    if ! plain_name "${2:-}" || ! plain_name "${3:-}"; then
        echo "promote: usage: memory-context.sh promote DRAFT NAME (DRAFT like decisions_draft)"
        return
    fi
    draft="$(memory_file "$2")"
    file="$(memory_file "$3")"
    if [ ! -s "$draft" ]; then
        echo "promote: no draft at $draft, $file left as it was"
        return
    fi
    change="$(line_change "$file" "$draft")"
    mv "$draft" "$file" && echo "PROMOTED: $file $change"
}

# Claude Code's per-project folder: the repo path with every character
# that isn't a letter or digit replaced by a dash.
project_dir() {
    echo "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects/$(printf '%s' "$repo" | sed 's/[^A-Za-z0-9]/-/g')"
}

# "yes" when a rule file's frontmatter has a paths: key, else "no".
has_paths() {
    LC_ALL=C awk 'NR == 1 && $0 != "---" {exit}
         NR > 1 && $0 == "---" {exit}
         /^paths:/ {found = 1; exit}
         END {print (found ? "yes" : "no")}' "$1"
}

audit_claude_md() {
    md=""
    for f in CLAUDE.md .claude/CLAUDE.md; do
        if [ -f "$repo/$f" ]; then md="$f"; break; fi
    done
    if [ -z "$md" ]; then
        echo "CLAUDE.md: none"
        echo "HOMES BLOCK: absent"
        return
    fi
    echo "CLAUDE.md: $md ($(wc -l < "$repo/$md" | tr -d ' ') lines)"
    if grep -q '^## Where context lives' "$repo/$md"; then
        echo "HOMES BLOCK: present"
    else
        echo "HOMES BLOCK: absent"
    fi
}

# The files one instruction file imports with @path, as absolute paths.
# Like Claude Code: fenced code and code spans are skipped, and a relative
# path starts at the importing file's folder. LC_ALL=C because a UTF-8
# locale drops a line that holds a byte that isn't UTF-8.
imports_of() {
    LC_ALL=C awk '/^[[:space:]]*(```|~~~)/ {fence = !fence; next} !fence' "$1" |
        LC_ALL=C sed 's/`[^`]*`//g' | LC_ALL=C tr -s '[:space:]' '\n' |
        LC_ALL=C sed -n 's/^@//p' |
        while IFS= read -r p; do
            case "$p" in
                "~/"*) p="$HOME/${p#"~/"}" ;;
                /*) ;;
                *) p="$(dirname "$1")/$p" ;;
            esac
            [ -f "$p" ] && (cd "$(dirname "$p")" && echo "$(pwd -P)/$(basename "$p")")
        done
} 2>/dev/null

# Everything imports reach from one file, to Claude Code's four hops.
import_tree() {
    [ "$2" -gt 0 ] || return 0
    imports_of "$1" | while IFS= read -r p; do
        echo "$p"
        import_tree "$p" $(($2 - 1))
    done
}

# What loads into every session here: the project's instruction files,
# what they import, and rules with no paths:. CLAUDE.md alone undercounts.
always_loaded() {
    for f in CLAUDE.md .claude/CLAUDE.md CLAUDE.local.md; do
        [ -f "$repo/$f" ] || continue
        echo "$repo/$f"
        import_tree "$repo/$f" 4
    done
    find "$repo/.claude/rules" -name '*.md' 2>/dev/null | sort | while IFS= read -r f; do
        [ "$(has_paths "$f")" = "no" ] && echo "$f"
    done
}

audit_always_loaded() {
    loaded="$(always_loaded | awk '!seen[$0]++')"
    total="$(echo "$loaded" | while IFS= read -r f; do [ -n "$f" ] && cat "$f"; done | wc -l | tr -d ' ')"
    echo "ALWAYS LOADED: $total lines"
    echo "$loaded" | while IFS= read -r f; do
        [ -n "$f" ] && echo "  ${f#"$repo"/} ($(wc -l < "$f" | tr -d ' ') lines)"
    done
} 2>/dev/null

# The user's own file loads in every session of every repo. It gets a line
# beside the total, not a place in it: this repo's /setup doesn't sort it,
# but a move into it is not a cut, and the size prices that move.
# shortcut: the file's own lines, not its imports or user rules; upgrade
# when a real /setup run moves text into one of those.
audit_user_claude_md() {
    f="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/CLAUDE.md"
    if [ ! -f "$f" ]; then
        echo "USER CLAUDE.md: none"
        return
    fi
    case "$f" in "$HOME"/*) shown="~${f#"$HOME"}" ;; *) shown="$f" ;; esac
    echo "USER CLAUDE.md: $shown ($(wc -l < "$f" | tr -d ' ') lines)"
}

# Code that names CLAUDE.md may parse its sections, so /setup must not move them.
# shortcut: tracked files and the literal name only; a script that builds the
# path from parts is missed. Upgrade if a real repo shows one.
audit_claude_md_readers() {
    readers="$(git -C "$repo" grep -l -F 'CLAUDE.md' -- . ':(exclude)*.md' ':(exclude).claude/*' ':(exclude)*/.claude/*' 2>/dev/null | head -20)"
    if [ -z "$readers" ]; then
        echo "CLAUDE.md READERS: none"
        return
    fi
    echo "CLAUDE.md READERS:"
    echo "$readers" | sed 's/^/  /'
}

# Homes git ignores: moving text into one from a tracked CLAUDE.md takes it
# out of the repo. Probes a path inside each folder, since the files may not
# exist yet. Reads $md from audit_claude_md.
audit_ignored_homes() {
    ignored=""
    for p in "$md" .claude/rules/ .claude/skills/ .claude/settings.json; do
        [ -n "$p" ] || continue
        probe="$p"
        case "$p" in */) probe="${p}x.md" ;; esac
        if git -C "$repo" check-ignore -q "$probe" 2>/dev/null; then
            ignored="$ignored $p"
        fi
    done
    echo "IGNORED HOMES:${ignored:- none}"
}

audit_rules() {
    rules="$(cd "$repo/.claude/rules" 2>/dev/null && find . -name '*.md' | sed 's|^\./||' | sort)"
    if [ -z "$rules" ]; then
        echo "RULES: none"
        return
    fi
    echo "RULES:"
    echo "$rules" | while read -r f; do
        echo "  $f (paths: $(has_paths "$repo/.claude/rules/$f"))"
    done
}

audit_memory_gitignore() {
    ignore="$repo/.memories/.gitignore"
    # decisions.md is meant to be committed; if git ignores it, the repo keeps all memory private.
    if git -C "$repo" check-ignore -q .memories/decisions.md 2>/dev/null; then
        echo "MEMORY GITIGNORE: ignored"
    elif [ ! -f "$ignore" ]; then
        echo "MEMORY GITIGNORE: missing"
    elif grep -qx 'current_state.md' "$ignore" && grep -qx 'session_log.md' "$ignore"; then
        echo "MEMORY GITIGNORE: ok"
    else
        echo "MEMORY GITIGNORE: incomplete"
    fi
}

# shortcut: a text match, not a JSON parse; upgrade if settings files
# start mentioning CLAUDE.md in an "ask" list for some other reason.
audit_ask_rules() {
    settings="$repo/.claude/settings.json"
    if grep -q '"ask"' "$settings" 2>/dev/null && grep -q 'CLAUDE\.md' "$settings" 2>/dev/null; then
        echo "ASK RULES: present"
    else
        echo "ASK RULES: absent"
    fi
}

audit_native_memory() {
    n="$(find "$(project_dir)/memory" -name '*.md' 2>/dev/null | wc -l | tr -d ' ')"
    if [ "$n" -eq 0 ]; then
        echo "NATIVE MEMORY: none"
    else
        echo "NATIVE MEMORY: $n files"
    fi
}

audit() {
    header
    audit_claude_md
    audit_always_loaded
    audit_user_claude_md
    audit_claude_md_readers
    audit_ignored_homes
    audit_rules
    audit_memory_gitignore
    audit_ask_rules
    audit_native_memory
}

# The page is built by memory_page.py, outside the repo. The folders come
# from here so a worktree shows the same state /load reads.
browse() {
    if [ -z "$dir" ]; then
        echo "MEMORY: none. /save writes the first one."
        return
    fi
    if ! built="$(python3 "$here/memory_page.py" --repo "$repo" --memory "$dir" --state "$state_dir" 2>&1)"; then
        echo "FAILED: the page was not built (needs python3, 3.9 or newer)"
        printf '%s\n' "$built" | tail -3
        return
    fi
    printf '%s\n' "$built"
    [ "$open_page" -eq 1 ] || return
    page="$(printf '%s\n' "$built" | sed -n 's/^PAGE: //p')"
    opener=xdg-open
    [ "$(uname)" = Darwin ] && opener=open
    if "$opener" "$page" >/dev/null 2>&1; then
        echo "OPENED: yes"
    else
        echo "OPENED: no, open the file by hand"
    fi
}

case "$mode" in
    digest) digest ;;
    save) save ;;
    log) log_entry "$@" ;;
    write | append) write_memory "$@" ;;
    promote) promote_draft "$@" ;;
    audit) audit ;;
    homes) cat "$here/../references/homes.md" 2>/dev/null ;;
    subagent) subagent_gotchas ;;
    recall) recall ;;
    browse) browse ;;
    *) load ;;
esac
exit 0

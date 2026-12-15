#!/bin/bash
# Re-run the scripted part of the usage review into one output folder.
# Usage: eval/usage/remeasure.sh OUT_DIR CUTOFF_ISO REPO_KEY=REPO_PATH...
#   REPO_KEY is the transcript folder name after "-Projects-"
#   (e.g. my-app, org-api); REPO_PATH is the checkout.
#   EXCLUDE="key1 key2" keeps those repos (a hold-out, a repo with no
#   memory) out of the period table.
# Then: give OUT_DIR/coding/sheet.jsonl to two blind coders (brief in
# report.md), save their JSONL replies as OUT_DIR/coding/A.jsonl and
# B.jsonl, and run for each coder X:
#   recurrence.py score OUT_DIR OUT_DIR/coding/X.jsonl > OUT_DIR/coding/score-X.jsonl
#   recurrence.py agree OUT_DIR/coding/score-A.jsonl OUT_DIR/coding/score-B.jsonl
# Adjudicate every "recurred" against sampled failures before counting it.
set -eu
out=$1 cutoff=$2
shift 2
here=$(cd "$(dirname "$0")" && pwd)
projects="$HOME/.claude/projects"
dirs=()
for pair in "$@"; do
    key=${pair%%=*}
    dirs+=("$projects/-Users-$(whoami)-Projects-$key")
done
mkdir -p "$out/coding"
python3 "$here/kit_events.py" "$out" "${dirs[@]}" > "$out/rollup.txt"
python3 "$here/dossiers.py" "$out" "${dirs[@]}" > /dev/null
python3 "$here/failures.py" "$out" "${dirs[@]}"
python3 "$here/recurrence.py" items "$out" "$@"
excludes=()
for key in ${EXCLUDE:-}; do
    excludes+=(--exclude "$key")
done
python3 "$here/periods.py" "$out" --cutoff "$cutoff" ${excludes[@]+"${excludes[@]}"} > "$out/periods.tsv"
python3 "$here/recurrence.py" sheet "$out" "$@" > "$out/coding/sheet.jsonl"
wc -l "$out/coding/sheet.jsonl"
cat "$out/periods.tsv"

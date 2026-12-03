#!/bin/bash
# Owner review snapshot of the newest golden run: named resume PDFs, page-1 PNGs, postings, result table.
# Private data: DEST must be outside the repo (e.g. ~/hermes-outputs/job-hunter-snapshots/<date>-<card>).
# Usage: snapshot_golden.sh <dest dir> <golden output txt>
set -u
REPO=~/Desktop/personal_coding/linkedin-scraper-to-listing
DEST=$1; RESULTS=$2
cd "$REPO"
PY="env -u PYTHONPATH .venv-career/bin/python"
mkdir -p "$DEST/resumes" "$DEST/screenshots" "$DEST/postings"
cp "$RESULTS" "$DEST/golden-results.txt"
for d in tests/golden/out/*/; do
  name=$(basename "$d")
  pdf=$(ls "$d"applications/*/Moiz_Khan_*.pdf 2>/dev/null | grep -v _Cover_Letter | head -1)   # the upload copy, never resume.pdf
  if [ -z "$pdf" ]; then echo "$name: no resume (gate rejected or trap)" >> "$DEST/index.txt"; continue; fi
  base=$(basename "$pdf" .pdf)
  cp "$pdf" "$DEST/resumes/${name}__${base}.pdf"
  $PY tools/career.py layout-shot "$pdf" "$DEST/screenshots/${name}__${base}-p1.png" >/dev/null 2>&1 \
    || echo "$name: layout-shot failed" >> "$DEST/index.txt"
  post=$(ls tests/golden/traps/"$name".md tests/golden/real/"$name"* 2>/dev/null | head -1)
  [ -n "$post" ] && cp "$post" "$DEST/postings/"
  echo "$name: $base.pdf" >> "$DEST/index.txt"
done
for k in resumes screenshots postings; do echo "$k: $(ls "$DEST/$k" | wc -l)"; done

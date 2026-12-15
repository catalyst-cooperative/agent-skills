#!/bin/sh
# Build one upload-ready ZIP per skill for chat apps: dist/<skill>.zip holding <skill>/SKILL.md etc.
# Usage: dev/scripts/build-skill-zips.sh [OUT_DIR] [REV]
# Only tracked files at REV are included; hidden files (such as .gitignore) are dropped
# because some chat uploaders reject them.
set -eu

out=${1:-dist}
rev=${2:-HEAD}
mkdir -p "$out"
out=$(cd "$out" && pwd)

for dir in skills/*/; do
    skill=$(basename "$dir")
    rm -f "$out/$skill.zip"
    git archive --format=zip --prefix="$skill/" -o "$out/$skill.zip" "$rev:skills/$skill"
    # Remove hidden files and any directory entries left empty by that.
    zip -q -d "$out/$skill.zip" '*/.*' >/dev/null 2>&1 || true
done

(cd "$out" && sha256sum ./*.zip > SHA256SUMS.txt)

#!/bin/sh
# Build one upload-ready ZIP per skill for chat apps: dist/<skill>.zip holding <skill>/SKILL.md etc.
# Usage: dev/scripts/build-skill-zips.sh [OUT_DIR] [REV]
# Skills come from the plugin's skills/ directory; REV may be any commit or tree.
# Only tracked files at REV are included; hidden files (such as .gitignore) are dropped
# because some chat uploaders reject them.
set -eu

case "${1:-}" in
-h | --help)
    cat <<'USAGE'
usage: build-skill-zips.sh [-h] [OUT_DIR] [REV]

Build one upload-ready ZIP per skill for chat apps: OUT_DIR/<skill>.zip holding
<skill>/SKILL.md and the rest of the skill, plus SHA256SUMS.txt.

  OUT_DIR  output directory (default: dist)
  REV      git revision to package (default: HEAD)

Only tracked files at REV are included; hidden files are dropped because some
chat uploaders reject them.
USAGE
    exit 0
    ;;
esac

out=${1:-dist}
rev=${2:-HEAD}
mkdir -p "$out"
out=$(cd "$out" && pwd)

skills_dir=plugins/catalyst-cooperative/skills

for dir in "$skills_dir"/*/; do
    skill=$(basename "$dir")
    rm -f "$out/$skill.zip"
    git archive --format=zip --prefix="$skill/" -o "$out/$skill.zip" "$rev:$skills_dir/$skill"
    # Remove hidden files and any directory entries left empty by that.
    zip -q -d "$out/$skill.zip" '*/.*' >/dev/null 2>&1 || true
done

(cd "$out" && sha256sum ./*.zip > SHA256SUMS.txt)

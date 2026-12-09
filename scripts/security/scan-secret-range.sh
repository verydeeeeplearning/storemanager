#!/usr/bin/env bash
# Scan only the commits under review, never the entire existing repository.
set -euo pipefail
if [ "$#" -ne 2 ]; then
  echo "Usage: scan-secret-range.sh BASE HEAD" >&2
  exit 2
fi
base=$(git rev-parse --verify --end-of-options "$1^{commit}")
head=$(git rev-parse --verify --end-of-options "$2^{commit}")
range="$base..$head"
scanner=${GITLEAKS_BIN:-gitleaks}
if ! command -v "$scanner" >/dev/null 2>&1; then
  echo "Secret check could not run: install Gitleaks 8.30.1 or set GITLEAKS_BIN." >&2
  exit 2
fi
tmp=$(mktemp -d "${TMPDIR:-/tmp}/storemanager-secret-check.XXXXXX")
trap 'rm -f -- "$tmp/config.toml" "$tmp/ignore" "$tmp/paths"; rmdir -- "$tmp"' EXIT
umask 077
printf '[extend]\nuseDefault = true\n' > "$tmp/config.toml"
: > "$tmp/ignore"
# Backup files are never permitted, even when an unrecognized secret format is used.
git log --full-history --format= --diff-merges=first-parent --diff-filter=AMT \
  --name-only -z --no-renames "$range" -- ':(glob)**/.env.bak*' > "$tmp/paths"
if [ -s "$tmp/paths" ]; then
  echo "Secret check blocked the change: an .env backup was added or changed." >&2
  exit 1
fi
# Neither matches nor source lines go to console, Actions logs, or report artifacts.
status=0
"$scanner" git --config "$tmp/config.toml" --gitleaks-ignore-path "$tmp/ignore" \
  --ignore-gitleaks-allow --redact=100 --no-banner --exit-code=37 \
  --max-decode-depth=2 --max-archive-depth=1 \
  --log-opts="--full-history --diff-merges=first-parent --no-ext-diff --no-textconv $range" \
  . >/dev/null 2>&1 || status=$?
case "$status" in
  0) echo "Secret check passed." ;;
  37) echo "Secret check blocked the change: possible credential in the commit range." >&2; exit 1 ;;
  *) echo "Secret check could not complete (scanner exit $status)." >&2; exit 2 ;;
esac

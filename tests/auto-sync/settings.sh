#!/bin/bash
# The shared Claude settings must survive apply + sync on two machines without a new commit,
# keep every key, and never carry one machine's temp path.
set -u
root="$(cd "$(dirname "$0")/../.." && pwd)"
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
fail=0
check() { if eval "$2"; then echo "ok  $1"; else echo "FAIL $1"; fail=1; fi; }
cp "$root"/.claude-settings.* "$work"; cd "$work" || exit 1
cp .claude-settings.shared.json before.json
copy_back=$(sed -n '/^claude="\$HOME/,/^fi$/p' "$root/private_dot_local/private_bin/executable_auto-add-push.sh")
[ -n "$copy_back" ] || { echo "FAIL sync block not found"; exit 1; }
sync_on() { # <home>: apply the settings there, then run the sync's copy-back block
  mkdir -p "$1/.claude"; touch "$1/.claude/settings.json"
  HOME=$1 CHEZMOI_SOURCE_DIR=$work bash "$root/dot_claude/modify_settings.json" <"$1/.claude/settings.json" >"$1/new" &&
    mv "$1/new" "$1/.claude/settings.json" && HOME=$1 bash -euo pipefail -c "$copy_back"
}
mkdir -p a/.claude; echo '{"model":"opus","effortLevel":"high"}' >a/.claude/settings.json
for home in a b a b; do sync_on "$work/$home" || fail=1; done
check "two machines cause no commit" 'cmp -s before.json .claude-settings.shared.json'
check "temp path is per machine" '[ "$(jq -r .env.TMPDIR b/.claude/settings.json)" = "$work/b/.cache/agent-tmp" ]'
check "per-machine keys stay" '[ "$(jq -r .effortLevel a/.claude/settings.json)" = high ]'
jq '.env.NEW="1"' a/.claude/settings.json >a/x && mv a/x a/.claude/settings.json
HOME=$work/a bash -euo pipefail -c "$copy_back"
check "a new key is shared, and nothing else changes" 'jq -e --slurpfile b before.json "del(.env.NEW) == \$b[0] and .env.NEW == \"1\"" .claude-settings.shared.json >/dev/null'
cp .claude-settings.shared.json before.json
# nothing to share: empty, blank, null, {}, only per-machine keys, cut off halfway
for text in '' $'\n' null '{}' '{"model":"opus"}' '{"env":{"TMPDIR":"/x","CLAUDE_CODE_TMPDIR":"/x"}}' '{"hooks":'; do
  printf '%s' "$text" >a/.claude/settings.json; cp before.json .claude-settings.shared.json
  HOME=$work/a bash -euo pipefail -c "$copy_back" 2>/dev/null
  check "settings file holding $(printf %q "$text") changes nothing" 'cmp -s before.json .claude-settings.shared.json'
done
rm a/.claude/settings.json
check "a missing settings file changes nothing" 'HOME=$work/a bash -euo pipefail -c "$copy_back" && cmp -s before.json .claude-settings.shared.json'
exit $fail

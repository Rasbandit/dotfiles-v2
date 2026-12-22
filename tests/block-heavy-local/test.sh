#!/usr/bin/env bash
# Tests for dot_claude/hooks/executable_block-heavy-local.sh (runs only on host open-claw).
hook="$(dirname "$0")/../../dot_claude/hooks/executable_block-heavy-local.sh"
[[ "$(uname -n)" == open-claw ]] || { echo "skip: not open-claw"; exit 0; }
fail=0
t() { # expected(0|2) command
  local out rc
  out=$(jq -n --arg c "$2" '{tool_input:{command:$c},cwd:"/tmp"}' | bash "$hook" 2>&1); rc=$?
  if [[ $rc -ne $1 ]]; then echo "FAIL (want $1 got $rc): $2"; fail=1; else echo "ok: $2"; fi
}
H=root@10.0.20.214
B="docker build"
t 0 "ssh $H \"$B -t kwsearch-x .\""
t 0 "ssh -oBatchMode=yes $H 'docker run --rm kwsearch-x'"
t 2 "ssh $H 'docker run qdrant/qdrant'"
t 2 "ssh $H \"$B -t Qdrant-x .\""
t 2 "$B ."
t 2 "ssh $H true; $B ."
t 2 "ssh $H true && docker run x"
t 2 "ssh $H true || $B ."
t 2 "ssh $H true | $B ."
t 2 "ssh $H 'x' ; $B ."
t 2 "ssh $H true > /tmp/o; $B ."
t 2 "ssh $H \$($B .)"
t 2 "\$($B .)"
t 2 "ssh $H \"\$($B .)\""
t 2 "ssh $H \`$B .\`; $B ."
t 2 "ssh $H true
$B ."
t 2 "ssh $H 'unterminated; $B ."
t 2 "ssh root@10.0.20.201 \"$B -t x .\""
t 2 "ssh other@host 'docker run x'"
exit $fail

#!/usr/bin/env bash
# Tests the port-zero kill rule. Only feeds JSON to the hook; never runs fuser.
# Usage: fuser-test.sh [hook path]   (runs only on host open-claw)
hook="${1:-$(dirname "$0")/../../dot_claude/hooks/executable_block-heavy-local.sh}"
[[ "$(uname -n)" == open-claw ]] || { echo "skip: not open-claw"; exit 0; }
fail=0
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
t() { # expected(0|2) command
  local out rc
  out=$(jq -n --arg c "$2" --arg d "$tmp" '{tool_input:{command:$c},cwd:$d}' | bash "$hook" 2>&1); rc=$?
  if [[ $rc -ne $1 ]]; then echo "FAIL (want $1 got $rc): $2"; fail=1; else echo "ok $1: $2"; fi
}
# Spelled through a variable so that running this file is not itself blocked.
F=fuser

# blocked forms
t 2 "$F -k 0/tcp"
t 2 "$F -k 0/udp"
t 2 "$F -k -n tcp 0"
t 2 "$F -k tcp 0"
t 2 "$F -k \$PORT/tcp"
t 2 "$F -k \"\${PORT:-0}/tcp\""
t 2 "$F -vk 0/tcp"
t 2 "$F -ki 0/tcp"
t 2 "$F --kill 0/tcp"
t 2 "$F -n tcp -k \"\$p\""
t 2 "$F 0/tcp -k"
t 2 "sudo /usr/sbin/$F -k 80/tcp 0/tcp"
t 2 "true && $F -k 2>&1 0/tcp"
t 2 "$F -k \\
0/tcp"
t 2 "bash -c '$F -k 0/tcp'"
t 2 "ssh root@10.0.20.214 '$F -k 0/tcp'"
t 2 "echo hi; $F -k 0/tcp"
t 2 "echo '$F -k 0/tcp' | bash"
t 2 "echo \"\$($F -k 0/tcp)\""

# heredoc and script files
t 2 "cat > x.sh <<'EOF'
$F -k 0/tcp
EOF"
t 2 "printf '#!/bin/sh\\n$F -k 0/tcp\\n' > x.sh"
printf '#!/bin/sh\nPORT=1\n%s -k "$PORT/tcp"\n' "$F" >"$tmp/bad.sh"
printf '# never %s -k 0/tcp\n%s -k 4978/tcp\n' "$F" "$F" >"$tmp/good.sh"
{ printf '%s -k 0/tcp\n' "$F"; head -c 210000 /dev/zero | tr '\0' a; } >"$tmp/big.sh"
t 2 "bash bad.sh"
t 2 "sh $tmp/bad.sh"
t 2 "timeout 30 bash ./bad.sh"
t 2 "bash -euo pipefail bad.sh"
t 2 "cd $tmp && bash bad.sh 2>&1 | tail"
t 0 "bash good.sh"
t 0 "bash missing.sh"
t 0 "bash big.sh"

# allowed
t 0 "$F -k 4978/tcp"
t 0 "$F -k 8000/tcp 4000/tcp"
t 0 "$F -k -n tcp 4000"
t 0 "$F 0/tcp"
t 0 "$F -v /tmp/somefile"
t 0 "$F -KILL /tmp/somefile"
t 0 "timeout -k 5 10 $F 0/tcp"
t 0 "echo 'never run $F -k 0/tcp'"
t 0 "grep -rn '$F -k 0/tcp' ."
t 0 "git commit -m 'fix: block $F -k 0/tcp'"
t 0 "git status"

# odd input must not fail closed
for raw in '' 'not json' '{}' '{"tool_input":{"command":null}}' '{"tool_input":{"command":"bash \"unterminated *"}}'; do
  printf '%s' "$raw" | bash "$hook" >/dev/null 2>&1; rc=$?
  if [[ $rc -ne 0 ]]; then echo "FAIL (got $rc) raw: $raw"; fail=1; else echo "ok 0 raw: $raw"; fi
done

# timing, worst case: a 200 KB script file
for _ in $(seq 4000); do echo "echo $F -k 4978/tcp padding padding"; done | head -c 204000 >"$tmp/large.sh"
for c in "git status" "$F -k 0/tcp" "bash large.sh"; do
  j=$(jq -n --arg c "$c" --arg d "$tmp" '{tool_input:{command:$c},cwd:$d}')
  s=${EPOCHREALTIME/./}; bash "$hook" <<<"$j" >/dev/null 2>&1; e=${EPOCHREALTIME/./}
  echo "time $(((e - s) / 1000)) ms: $c"
done
echo "fail=$fail"
exit $fail

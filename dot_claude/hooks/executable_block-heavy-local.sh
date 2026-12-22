#!/usr/bin/env bash
# PreToolUse:Bash hook. Blocks heavy local work on this shared box
# (full test suites, containers, release builds, Qdrant). Exit 2 = block.
set -euo pipefail

# The limit belongs to the shared VM; other machines sync this file but must not be blocked.
[[ "$(uname -n)" == open-claw ]] || exit 0

input=$(cat)
cmd=$(jq -r '.tool_input.command // empty' <<<"$input" 2>/dev/null || true)
[[ -z "$cmd" ]] && exit 0
hook_cwd=$(jq -r '.cwd // empty' <<<"$input" 2>/dev/null || true)

block() {
  echo "BLOCKED by block-heavy-local: $1. Run targeted tests only; verify on CI." >&2
  exit 2
}

# Allow: a command whose first word is ssh to FastRaid (the work runs there, not on this box).
# Never for the vector DB, and never with shell chaining/substitution/redirection outside
# the quoted ssh argument (conservative: anything unsure is not allowed).
ssh_only_quoted() {
  local s=$1 i c st=u nl=$'\n'
  for ((i = 0; i < ${#s}; i++)); do
    c=${s:i:1}
    case $st in
      u) case $c in
           "'") st=s ;;
           '"') st=d ;;
           ';' | '&' | '|' | '<' | '>' | '(' | ')' | '`' | '$' | '\\' | "$nl") return 1 ;;
         esac ;;
      s) [[ $c == "'" ]] && st=u ;;
      d) case $c in
           '"') st=u ;;
           '$' | '`' | '\\' | "$nl") return 1 ;;
         esac ;;
    esac
  done
  [[ $st == u ]]
}

shopt -s nocasematch
if [[ "$cmd" =~ ^[[:space:]]*ssh[[:space:]]+(-[^[:space:]]+[[:space:]]+)*root@10\.0\.20\.214[[:space:]] ]] \
   && ! [[ "$cmd" =~ qdrant ]] && ssh_only_quoted "$cmd"; then
  exit 0
fi
[[ "$cmd" =~ docker[[:space:]-]+compose[[:space:]].*(up|build) ]] && block "docker compose up/build"
[[ "$cmd" =~ (docker|podman)[[:space:]]+(build|run)[[:space:]] ]] && block "container build/run"
[[ "$cmd" =~ cargo[[:space:]]+(build|test|run)[[:space:]].*--release ]] && block "cargo release build"
[[ "$cmd" =~ ^act([[:space:]]|$) ]] && block "local CI runner (act)"

# Qdrant: the checker parses the command like bash does. 0 = proven safe
# (read-only/text use), 10 = starts Qdrant, 11 = unresolved. Unresolved, a
# missing checker, a crash or a timeout all fall back to the coarse text rule.
checker="$(dirname "${BASH_SOURCE[0]}")/block_heavy_local_qdrant.py"
rc=99 why=""
if [[ -r "$checker" ]]; then
  why=$(HOOK_CWD="$hook_cwd" timeout 5 python3 -I "$checker" <<<"$cmd" 2>/dev/null) && rc=0 || rc=$?
fi
case $rc in
  0) ;;
  10) block "Qdrant: $why" ;;
  *) [[ "$cmd" =~ qdrant ]] && [[ "$cmd" =~ (docker|podman|run|start) ]] && block "Qdrant (coarse rule; checker rc=$rc${why:+: $why})" ;;
esac

# Full test suites: test runners with no file/path/filter argument.
for runner in 'pytest' 'npm test' 'npm run test' 'pnpm test' 'yarn test' 'mix test' 'cargo test' 'go test ./...' 'vitest run' 'jest'; do
  if [[ "$cmd" =~ (^|[;&|[:space:]])${runner}[[:space:]]*($|[;&|]) ]]; then
    block "full test suite ('$runner' with no target)"
  fi
done
exit 0

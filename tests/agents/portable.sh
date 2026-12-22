#!/bin/bash
# Shared agent profiles run on several machines; an npx package without a
# version runs whatever npm publishes next, on every machine, unreviewed.
set -u
root="$(cd "$(dirname "$0")/../.." && pwd)"
fail=0
for f in "$root"/dot_claude/agents/*.md; do
  front="$(sed -n '2,/^---$/p' "$f")"
  # every package after "-y" must carry @<version>
  while read -r pkg; do
    [[ "$pkg" =~ ^@?[^@]+@[0-9][^\"]*$ ]] && continue
    echo "FAIL $(basename "$f") runs unpinned npm package $pkg"; fail=1
  done < <(grep -o -E '"-y", *"[^"]+"' <<<"$front" | sed -E 's/.*"([^"]+)"$/\1/')
done
[ $fail -eq 0 ] && echo "ok  agent profiles pin npx packages"
exit $fail

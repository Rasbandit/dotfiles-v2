#!/usr/bin/env bash
# PreToolUse:Agent|Workflow hook. Subagents must not run on Fable (cost).
# Exit 2 = block. Fork subagents inherit the parent model; this cannot stop those.
set -euo pipefail
input=$(cat)
# Agent tool: explicit model override. Workflow tool: model option inside the script text.
hit=$(jq -r '
  (.tool_input.model // "" | ascii_downcase | test("fable")) as $a
  | ((.tool_input.script // "") | ascii_downcase | test("model[\"'"'"']?[[:space:]]*:[[:space:]]*[\"'"'"'][^\"'"'"']*fable")) as $w
  | if $a or $w then "yes" else "no" end' <<<"$input" 2>/dev/null || echo no)
if [[ "$hit" == yes ]]; then
  echo "BLOCKED by block-fable-subagents: subagents may not use Fable. Omit model (default sonnet) or pass sonnet/haiku/opus." >&2
  exit 2
fi

#!/usr/bin/env bash
# PreToolUse:Agent|Workflow hook. Subagents must not run on Fable (cost).
# Exit 2 = block; input it cannot read is let through.
# Not seen: a fork (it inherits the parent model) and a workflow started by name.
set -euo pipefail
input=$(cat)
field() { jq -r "$1 // empty | strings" <<<"$input" 2>/dev/null || true; }
model=$(field .tool_input.model)
script=$(field .tool_input.script)
path=$(field .tool_input.scriptPath)
[[ -f "$path" && -r "$path" ]] && script+=$'\n'$(<"$path")
# In a script the model is a string of its own ("fable", `claude-fable-5`), wherever it is set; prose is not.
quote="[\"'\`]"
if [[ "${model,,}" == *fable* ]] || grep -qiE "$quote[a-z0-9.-]*fable[]a-z0-9.[-]*$quote" <<<"$script"; then
  echo "BLOCKED by block-fable-subagents: subagents may not use Fable. Omit model (default sonnet) or pass sonnet/haiku/opus." >&2
  exit 2
fi

#!/bin/bash
# A directory removed upstream must not crash cleanup (it aborted the sync before apply).
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
export HOME=$(mktemp -d)
trap 'rm -rf "$HOME"' EXIT
source <(sed -n '/^_dots_cleanup_removed()/,/^}/p' "$root/dot_bash_functions")
chezmoi() { :; }  # nothing is managed any more
mkdir -p "$HOME/gone" "$HOME/kept"
touch "$HOME/gone/f" "$HOME/kept/f" "$HOME/kept/untracked"
_dots_cleanup_removed $'gone\ngone/f\nkept\nkept/f'
[ ! -e "$HOME/gone" ] && [ ! -e "$HOME/kept/f" ] && [ -e "$HOME/kept/untracked" ]
echo "ok  removed directories are cleaned up"

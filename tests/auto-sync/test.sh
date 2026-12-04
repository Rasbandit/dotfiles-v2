#!/bin/bash
# A conflicting remote must leave the repo clean on main, with a failure flag.
set -u
script="$(cd "$(dirname "$0")/../.." && pwd)/private_dot_local/private_bin/executable_auto-add-push.sh"
export HOME=$(mktemp -d) GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
export GIT_CONFIG_NOSYSTEM=1
repo="$HOME/.local/share/chezmoi"
mkdir -p "$HOME/.local/bin" "$repo"
printf '#!/bin/sh\nexit 0\n' > "$HOME/.local/bin/chezmoi"
cp "$HOME/.local/bin/chezmoi" "$HOME/.local/bin/notify-send"
chmod +x "$HOME/.local/bin/"*
echo '_dots_cleanup_removed(){ :; }; _dots_sync_watched(){ :; }' > "$HOME/.bash_functions"
git init -q --bare -b main "$HOME/remote.git"
git init -q -b main "$repo"; cd "$repo"
echo base > f; git add f; git commit -qm base; git remote add origin "$HOME/remote.git"; git push -qu origin main
git clone -q "$HOME/remote.git" "$HOME/other"
(cd "$HOME/other" && echo theirs > f && git commit -qam theirs && git push -q)
echo ours > f
# keep the script from repointing origin at GitHub
git config url."$HOME/remote.git".insteadOf https://github.com/Rasbandit/dotfiles-v2.git
bash "$script" >/dev/null 2>&1; rc=$?
fail=0
check() { if eval "$2"; then echo "ok  $1"; else echo "FAIL $1"; fail=1; fi; }
check "exits non-zero" '[ $rc -ne 0 ]'
check "stays on main" '[ "$(git symbolic-ref --short -q HEAD)" = main ]'
check "tree is clean" '[ -z "$(git status --porcelain)" ]'
check "writes failure flag" '[ -f "$HOME/.local/share/.chezmoi-sync-failed" ]'
git merge -q -X ours --no-edit origin/main
bash "$script" >/dev/null 2>&1
check "success clears flag" '[ ! -f "$HOME/.local/share/.chezmoi-sync-failed" ]'
check "success pushes" '[ "$(git rev-parse main)" = "$(git rev-parse origin/main)" ]'
rm -rf "$HOME"; exit $fail

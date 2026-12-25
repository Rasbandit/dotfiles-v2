#!/bin/bash
set -euo pipefail

# cron runs with a minimal PATH; chezmoi lives in ~/.local/bin
export PATH="$HOME/.local/bin:$PATH"

CHEZMOI_DIR="$HOME/.local/share/chezmoi"

cd "$CHEZMOI_DIR"

# One run at a time. Any failure leaves a flag that .bashrc shows at login.
FAIL_FLAG="$HOME/.local/share/.chezmoi-sync-failed"
exec 9>"$CHEZMOI_DIR/.git/auto-sync.lock"
flock -n 9 || exit 0
trap 'rc=$?; if [ $rc -eq 0 ]; then rm -f "$FAIL_FLAG"; else date "+%F %T exit $rc" > "$FAIL_FLAG"; notify-send "Chezmoi sync ERROR" "Resolve in $CHEZMOI_DIR" 2>/dev/null || true; fi' EXIT

REMOTE_BRANCH="origin/main"
LOCAL_BRANCH="main"

# --- Use HTTPS (gh credential helper handles auth) and never prompt: nobody is watching cron ---
REMOTE_URL="https://github.com/Rasbandit/dotfiles-v2.git"
git remote set-url origin "$REMOTE_URL"
git config --replace-all remote.origin.pushurl "$REMOTE_URL"  # set-url fails if there are several
# Workstations rewrite github.com HTTPS to SSH, which makes 1Password prompt. Git uses the
# longest match, so mapping this exact URL to itself wins, for this script only.
export GIT_TERMINAL_PROMPT=0 GIT_CONFIG_COUNT=1
export GIT_CONFIG_KEY_0="url.$REMOTE_URL.insteadOf" GIT_CONFIG_VALUE_0="$REMOTE_URL"
# 1Password signing prompts too, so auto commits go unsigned there. On-disk keys still sign.
if [[ "$(git config gpg.ssh.program || true)" == *op-ssh-sign ]]; then
    export GIT_CONFIG_COUNT=2 GIT_CONFIG_KEY_1=commit.gpgsign GIT_CONFIG_VALUE_1=false
fi

# Never commit on a detached HEAD or mid-merge: those commits would never be pushed.
if [ "$(git symbolic-ref --short -q HEAD)" != "$LOCAL_BRANCH" ] || [ -e .git/MERGE_HEAD ]; then
    echo "Repo is not cleanly on $LOCAL_BRANCH; refusing to sync."
    exit 1
fi

# --- 1. Re-add local edits to already-tracked files ---
source "$HOME/.bash_functions"
chezmoi re-add

# re-add skips modify_ scripts, so copy the shared Claude settings back by hand
# (minus the temp paths: modify_settings.json sets those per machine)
claude="$HOME/.claude/settings.json"
if [ -f "$claude" ]; then
    shared=$(jq --slurpfile k .claude-settings.local-keys 'delpaths([$k[0][] | [.]]) | del(.env.TMPDIR, .env.CLAUDE_CODE_TMPDIR) | del(.env | select(. == {})) | select(type == "object" and length > 0)' "$claude")
    # nothing to share (a blank or reset file) must not empty the settings of every machine
    [ -z "$shared" ] || jq -e -n --argjson a "$shared" --slurpfile b .claude-settings.shared.json '$a == $b[0]' >/dev/null ||
        printf '%s\n' "$shared" > .claude-settings.shared.json
fi

# --- 2. Stage and commit local changes ---
git add -A
if [ -n "$(git diff --cached --name-only)" ]; then
    timestamp=$(date +"%Y-%m-%d %H:%M")
    git commit -m "$timestamp"
    echo "Committed local changes."
fi

# --- 3. Fetch and handle remote changes ---
git fetch origin

OLD_HEAD=$(git rev-parse "$LOCAL_BRANCH")
MANAGED_BEFORE=$(chezmoi managed 2>/dev/null | sort)

# Merge, not rebase: replaying a pile of hourly commits conflicts repeatedly.
if ! git merge --no-edit "$REMOTE_BRANCH"; then
    git merge --abort
    echo "Merge conflict with $REMOTE_BRANCH. Run: git merge $REMOTE_BRANCH"
    exit 1
fi

# --- 3a. Clean up files removed by remote ---
_dots_cleanup_removed "$MANAGED_BEFORE"

# --- 3b. Check if pulled changes include ansible updates ---
ANSIBLE_FLAG="$HOME/.local/share/.ansible-pending"
if git diff --name-only "$OLD_HEAD" HEAD -- ansible/ | grep -q .; then
    MACHINE_TYPE=$(cat "$HOME/.config/chezmoi/machine-type" 2>/dev/null || echo "desktop")
    if [ "$MACHINE_TYPE" = "server" ]; then
        touch "$ANSIBLE_FLAG"
        echo "Ansible changes detected — flag written for login warning."
    else
        notify-send "Dotfiles: Ansible changes pending" "Run 'dots_provision' to install/update packages."
        echo "Ansible changes detected — notification sent."
    fi
fi

# --- 4. Apply remote changes + sync watched paths ---
if [ -n "$(chezmoi diff --no-pager)" ]; then  # not "| grep -q": SIGPIPE + pipefail made this always false
    echo "Changes detected, applying..."
    # Non-templates were just re-added, so forcing them loses nothing. Without this a
    # headless prompt fails, and the next re-add reverts what was pulled.
    if ! { chezmoi apply --force --exclude=templates && chezmoi apply; }; then
        echo "Failed to apply. Run: chezmoi apply -v"
        exit 1
    fi
    echo "Changes applied successfully."
else
    echo "No chezmoi changes to apply."
fi

# --- 5. Sync watched paths (add new files from watched dirs) ---
_dots_sync_watched

# --- 6. Commit any new watched files and push ---
git add -A
if [ -n "$(git diff --cached --name-only)" ]; then
    timestamp=$(date +"%Y-%m-%d %H:%M")
    git commit -m "$timestamp"
    echo "Committed new watched files."
fi

if [ "$(git rev-parse "$LOCAL_BRANCH")" != "$(git rev-parse "$REMOTE_BRANCH")" ]; then
    echo "Pushing to remote..."
    git push
else
    echo "No changes to push."
fi

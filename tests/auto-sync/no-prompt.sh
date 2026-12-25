#!/bin/bash
# The hourly sync is headless: it must never use SSH or 1Password signing, which prompt on screen.
set -u
script="$(cd "$(dirname "$0")/../.." && pwd)/private_dot_local/private_bin/executable_auto-add-push.sh"
export HOME=$(mktemp -d) GIT_CONFIG_NOSYSTEM=1
trap 'rm -rf "$HOME"' EXIT
repo="$HOME/.local/share/chezmoi"; bin="$HOME/.local/bin"; calls="$HOME/calls"
mkdir -p "$bin" "$repo"; touch "$calls"
printf '#!/bin/sh\nexit 0\n' > "$bin/chezmoi"; cp "$bin/chezmoi" "$bin/notify-send"
# stand-ins that record the call and fail, like a prompt nobody answers
for name in ssh op-ssh-sign; do printf '#!/bin/sh\necho %s >> "%s"\nexit 1\n' "$name" "$calls" > "$bin/$name"; done
# stand-in for HTTPS: records the URL git asked for, then serves the local bare repo
real=$(command -v git)
cat > "$bin/git" <<WRAP
#!/bin/bash
case "\$1" in
  fetch|push)
    url=\$("$real" remote get-url \$([ "\$1" = push ] && echo --push) origin)
    echo "\$1 \$url" >> "$calls"
    case "\$url" in
      https://*) [ "\$1" = push ] && exec "$real" push -q "$HOME/remote.git" main
                 exec "$real" fetch -q "$HOME/remote.git" main:refs/remotes/origin/main ;;
    esac ;;
esac
exec "$real" "\$@"
WRAP
chmod +x "$bin/"*
echo '_dots_cleanup_removed(){ :; }; _dots_sync_watched(){ :; }' > "$HOME/.bash_functions"
"$real" config --global user.name t; "$real" config --global user.email t@t
"$real" init -q --bare -b main "$HOME/remote.git"; "$real" init -q -b main "$repo"; cd "$repo" || exit 1
echo base > f; "$real" add f; "$real" commit -qm base; "$real" push -q "$HOME/remote.git" main
# the workstation git config: HTTPS rewritten to SSH, SSH push URL, 1Password signing
"$real" config --global url."git@github.com:".insteadOf https://github.com/
"$real" config --global commit.gpgsign true; "$real" config --global gpg.format ssh
"$real" config --global user.signingkey "ssh-ed25519 AAAA"
"$real" config --global gpg.ssh.program "$bin/op-ssh-sign"
"$real" remote add origin https://github.com/Rasbandit/dotfiles-v2.git
"$real" remote set-url --push origin git@github.com:Rasbandit/dotfiles-v2.git
"$real" config --add remote.origin.pushurl git@github.com:Rasbandit/second.git
echo changed > f
GIT_SSH="$bin/ssh" timeout 30 bash "$script" >"$HOME/out" 2>&1; rc=$?
fail=0
check() { if eval "$2"; then echo "ok  $1"; else echo "FAIL $1"; fail=1; fi; }
check "sync succeeds" '[ $rc -eq 0 ]'
check "never signs with 1Password" '! grep -q op-ssh-sign "$calls"'
check "fetches over HTTPS" 'grep -q "^fetch https://" "$calls"'
check "pushes over HTTPS" 'grep -q "^push https://" "$calls"'
check "never uses SSH" '! grep -qE "^ssh|git@" "$calls"'
check "local edit reaches the remote" '[ "$("$real" -C "$HOME/remote.git" show main:f)" = changed ]'
# a machine with an on-disk key keeps signing
ssh-keygen -q -t ed25519 -N '' -f "$HOME/key"
"$real" config --global --unset gpg.ssh.program; "$real" config --global user.signingkey "$HOME/key.pub"
echo again > f
GIT_SSH="$bin/ssh" timeout 30 bash "$script" >"$HOME/out" 2>&1; rc=$?
check "on-disk key: sync succeeds" '[ $rc -eq 0 ]'
check "on-disk key: commit is signed" '"$real" -C "$HOME/remote.git" cat-file commit main | grep -q "^gpgsig"'
[ $fail -eq 0 ] || { cat "$calls"; tail -5 "$HOME/out"; }
exit $fail

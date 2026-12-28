#!/bin/bash
# check-backup.sh against a fake ssh: each case is one way a backup config passes or fails.
T="$(cd "$(dirname "$0")/../.." && pwd)/dot_claude/skills/unraid-docker/scripts/check-backup.sh"
S=$(mktemp -d); trap 'rm -rf "$S"' EXIT
mkdir -p "$S/bin"
cat > $S/bin/ssh <<'X'
#!/bin/bash
[ "$1" = -n ] && shift; shift
case "$1" in
  cat*) printf '%s' "$CFG" ;;
  *"docker ps"*) [ "$DOCKER_DOWN" = 1 ] && { echo "Cannot connect to the Docker daemon" >&2; exit 1; }; printf '/app\t%s\n' "$SRC" ;;
  du*) echo 2097152 ;;
esac
X
chmod +x $S/bin/ssh
bad=0
check() { # name want-rc config source docker-down [container]
    out=$(PATH=$S/bin:$PATH CFG="$3" SRC="$4" DOCKER_DOWN="${5:-0}" bash "$T" h ${6:-} 2>&1); rc=$?
    [ $((rc != 0)) = "$2" ] || { echo "not ok: $1 (rc=$rc) $out"; bad=1; }
}
A=/mnt/cache/appdata/app
check "unanchored .cache" 1 '{"globalExclusions":".cache","containerSettings":{}}' $A/.cache
check "own glob covers folder" 1 '{"containerSettings":{"app":{"exclude":"*/models"}}}' $A/models
check "literal global drops folder" 0 "{\"globalExclusions\":\"$A/models\",\"containerSettings\":{}}" $A/models
check "skipBackup ignored folder" 0 '{"globalExclusions":"*/cache","containerSettings":{"app":{"skipBackup":"yes"}}}' $A/cache
check "docker down" 1 '{}' x 1
check "below excluded folder" 1 '{"globalExclusions":"*/huggingface/hub","containerSettings":{}}' $A/huggingface/hub/x
check "no appdata mount" 0 '{}' /mnt/user/data 0 app
[ $bad = 0 ] && echo ok
exit $bad

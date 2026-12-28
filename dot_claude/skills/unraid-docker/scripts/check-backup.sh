#!/bin/bash
# check-backup.sh <host-ip> [container]: find containers that will break or bloat appdata.backup.
# FAIL = a global exclude covers a whole mapped folder, so tar verification fails the run.
# BIG  = a mapped appdata folder over 1 GB: exclude it if it can be re-downloaded.
set -euo pipefail
host="${1:?usage: check-backup.sh <host-ip> [container]}"
only="${2:-}"
config="${BACKUP_CONFIG:-/boot/config/plugins/appdata.backup/config.json}"
json=$(ssh "root@$host" "cat '$config'")
# name<TAB>source, appdata binds only (the plugin leaves external volumes out)
mounts=$(ssh "root@$host" 'docker ps -aq | xargs -r docker inspect --format "{{\$n := .Name}}{{range .Mounts}}{{if eq .Type \"bind\"}}{{\$n}}{{\"\t\"}}{{.Source}}{{println}}{{end}}{{end}}"' |
    sed 's#^/##' | grep -E $'\t/mnt/[^/]+/appdata/' || true)
globals=$(jq -r '.globalExclusions // ""' <<<"$json" | tr -d '\r')
rc=0 seen=0
while IFS=$'\t' read -r name src; do
    [ -n "$name" ] || continue
    [ -z "$only" ] || [ "$name" = "$only" ] || continue
    seen=1
    IFS=$'\t' read -r skip verify < <(jq -r --arg n "$name" '.containerSettings[$n] as $c |
        [($c.skip // "no"), (($c.verifyBackup // "") | if . == "" then "default" else . end)] | @tsv' <<<"$json")
    [ "$skip" = yes ] && continue
    # A container's own exclude of a whole folder drops it cleanly. A global pattern does not.
    own=$(jq -r --arg n "$name" '.containerSettings[$n].exclude // ""' <<<"$json" | tr -d '\r')
    sed 's#/$##' <<<"$own" | grep -qxF -- "$src" && continue
    excluded=""
    while IFS= read -r pat; do
        [ -n "$pat" ] || continue
        # shellcheck disable=SC2053  # the exclude is a glob on purpose
        [[ "$src" == $pat ]] && excluded="$pat"
    done <<<"$globals"
    if [ -n "$excluded" ]; then
        [ "$verify" = no ] || { echo "FAIL $name: global exclude '$excluded' covers mapped folder $src"; rc=1; }
        continue
    fi
    kb=$(ssh -n "root@$host" "du -sk '$src' 2>/dev/null | cut -f1")
    ((${kb:-0} < 1048576)) || echo "BIG  $name: $src is $((kb / 1048576)) GB"
done <<<"$mounts"
[ -z "$only" ] || [ $seen = 1 ] || { echo "FAIL $only: no appdata mounts found (wrong name, or data outside appdata is not backed up)"; rc=1; }
[ $rc != 0 ] || echo "no verification failures on $host"
exit $rc

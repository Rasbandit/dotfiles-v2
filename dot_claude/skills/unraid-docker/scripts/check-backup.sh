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
raw=$(ssh "root@$host" 'set -o pipefail; docker ps -aq | xargs -r docker inspect --format "{{\$n := .Name}}{{range .Mounts}}{{if eq .Type \"bind\"}}{{\$n}}{{\"\t\"}}{{.Source}}{{println}}{{end}}{{end}}"')
mounts=$(sed 's#^/##' <<<"$raw" | grep -E $'\t/mnt/[^/]+/appdata/' || true)
globals=$(jq -r '.globalExclusions // ""' <<<"$json" | tr -d '\r')
rc=0 seen=0
while IFS=$'\t' read -r name src; do
    [ -n "$name" ] || continue
    [ -z "$only" ] || [ "$name" = "$only" ] || continue
    seen=1
    IFS=$'\t' read -r skip verify < <(jq -r --arg n "$name" '.containerSettings[$n] as $c |
        [(if $c.skip == "yes" or $c.skipBackup == "yes" then "yes" else "no" end), (($c.verifyBackup // "") | if . == "" then "default" else . end)] | @tsv' <<<"$json")
    [ "$skip" = yes ] && continue
    own=$(jq -r --arg n "$name" '.containerSettings[$n].exclude // ""' <<<"$json" | tr -d '\r')
    # A literal line equal to the mapped folder makes the plugin drop that folder, from either list.
    lines=$(sed 's#/$##' <<<"$own"$'\n'"$globals")
    grep -qxF -- "$src" <<<"$lines" && continue
    excluded=""
    while IFS= read -r pat; do
        [ -n "$pat" ] || continue
        # shellcheck disable=SC2053  # the exclude is a glob on purpose
        # tar excludes are unanchored and also match everything below a matched folder
        [[ "$src" == $pat || "$src" == */$pat || "$src" == $pat/* || "$src" == */$pat/* ]] && excluded="$pat"
    done <<<"$lines"
    if [ -n "$excluded" ]; then
        [ "$verify" = no ] || { echo "FAIL $name: exclude '$excluded' covers mapped folder $src (add that path to the container's exclude)"; rc=1; }
        continue
    fi
    kb=$(ssh -n "root@$host" "du -sk '$src' 2>/dev/null | cut -f1")
    ((${kb:-0} < 1048576)) || echo "BIG  $name: $src is $((kb / 1048576)) GB"
done <<<"$mounts"
if [ -n "$only" ] && [ $seen = 0 ]; then
    if ssh -n "root@$host" "docker inspect --type container '$only'" >/dev/null 2>&1; then
        echo "NOTE $only: no appdata mounts, so nothing to back up (data outside appdata is NOT backed up)"
    else
        echo "FAIL $only: no such container"; rc=1
    fi
fi
[ $rc != 0 ] || echo "no verification failures on $host"
exit $rc

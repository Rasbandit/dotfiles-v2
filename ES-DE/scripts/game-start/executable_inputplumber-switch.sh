#!/bin/bash
# Switch games only: wrap physical pads in identical virtual Xbox pads so Ryujinx's saved ids always match.
[ "$3" = "switch" ] || exit 0

# Physical pads still lacking a virtual twin (Xbox Series via xone, or 360-type like the Flydigi).
VIRTUAL='Microsoft (Xbox Series S\|X Controller|X-Box 360 pad)'
need=$(awk -v RS= -v v="Name=\"Microsoft (Xbox Series S[|]X Controller|X-Box 360 pad)\"" \
  -v p='Name="Microsoft (Xbox Controller|X-Box 360 pad)"' \
  '/Sysfs=\/devices\/virtual\// { if ($0 ~ v) n--; next } $0 ~ p { n++ } END { print n+0 }' /proc/bus/input/devices)

# Ryujinx numbers players in the order pads appear, so block until every virtual pad exists.
# Listen to udev before enabling so no add event is missed.
coproc UDEV { exec stdbuf -oL udevadm monitor --udev --subsystem-match=input --property; }

sudo -n /usr/bin/systemctl start inputplumber && inputplumber devices manage-all --enable >/dev/null \
  || { logger -t inputplumber-switch "failed to enable InputPlumber"; kill "$UDEV_PID"; exit 0; }

devpath=
deadline=$((SECONDS + 10))
while [ "$need" -gt 0 ] && IFS= read -r -t $((deadline - SECONDS)) line <&"${UDEV[0]}"; do
  # The physical 360 pad shares the virtual pad's name, so count virtual devices only.
  case $line in DEVPATH=*) devpath=${line#DEVPATH=} ;; esac
  [[ $devpath == /devices/virtual/* && $line =~ ^NAME=\"$VIRTUAL\"$ ]] && need=$((need - 1))
done
kill "$UDEV_PID"
[ "$need" -le 0 ] || logger -t inputplumber-switch "timed out, $need virtual pad(s) missing"

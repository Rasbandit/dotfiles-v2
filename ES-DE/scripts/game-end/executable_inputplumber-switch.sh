#!/bin/bash
# Give the physical pads back to everything else once the Switch game exits.
[ "$3" = "switch" ] || exit 0
inputplumber devices manage-all
# InputPlumber unlocks the hidden pads asynchronously. Stopping it first leaves them mode 000.
locked() { [ -n "$(find /dev/input -maxdepth 1 \( -name 'event*' -o -name 'js*' \) -perm 000)" ]; }
deadline=$((SECONDS + 10))
while locked && [ "$SECONDS" -lt "$deadline" ]; do sleep 0.1; done
locked && logger -t inputplumber-switch "pads still locked, replug the controller"
sudo -n /usr/bin/systemctl stop inputplumber

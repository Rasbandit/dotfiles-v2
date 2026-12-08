#!/usr/bin/env python3
"""Pin Ryujinx players 1-4 to InputPlumber's virtual pads (Xbox 360 or Series), all with the same settings.

InputPlumber gives pads of one type the same SDL GUID, so ids are "<n>-<GUID>"; Ryujinx binds
pads by connect order. Empty slots reuse the last connected type for pads plugged in mid-game.
Per-game configs override the global one, so both are written (except Smash). Settings come from
~/.config/Ryujinx/input-player-template.json (synced by chezmoi), so Ryujinx rewriting
Config.json can't drift them. ES-DE args: $1 rom, $2 game name, $3 system.
"""
import json, os, re, sys

# InputPlumber virtual pad name -> SDL GUID
GUIDS = {
    "Microsoft X-Box 360 pad": "00000003-045e-0000-8e02-000001000000",
    "Microsoft Xbox Series S|X Controller": "00000003-045e-0000-120b-000001000000",
}
DEFAULT_GUID = GUIDS["Microsoft Xbox Series S|X Controller"]
KEEP_OWN_INPUT = {"01006a800016e000"}  # Smash: GameCube controllers
PLAYERS = 4
DIR = os.path.expanduser("~/.config/Ryujinx")


def virtual_guids(proc):
    found = []
    for block in proc.split("\n\n"):
        name = re.search(r'^N: Name="(.*)"$', block, re.M)
        if name and name[1] in GUIDS and "Sysfs=/devices/virtual/" in block:
            found.append(GUIDS[name[1]])
    return found


def players(template, guids):
    slots = guids[:PLAYERS]
    slots += [slots[-1] if slots else DEFAULT_GUID] * (PLAYERS - len(slots))
    return [dict(template, id=f"{slots[:n].count(g)}-{g}", player_index=f"Player{n + 1}",
                 name=f"Xbox Controller ({n})") for n, g in enumerate(slots)]


def config_paths(rom):
    paths = [os.path.join(DIR, "Config.json")]
    title = re.search(r"\[([0-9a-fA-F]{16})\]", rom)
    if title and title[1].lower() not in KEEP_OWN_INPUT:
        paths.append(os.path.join(DIR, "games", title[1].lower(), "Config.json"))
    return paths


def main():
    if sys.argv[3:4] != ["switch"]:
        return
    try:
        with open(os.path.join(DIR, "input-player-template.json")) as f:
            template = json.load(f)
    except FileNotFoundError:
        return  # Ryujinx never run on this machine yet
    with open("/proc/bus/input/devices") as f:
        pads = players(template, virtual_guids(f.read()))
    for path in config_paths(sys.argv[1]):
        try:
            with open(path) as f:
                cfg = json.load(f)
        except FileNotFoundError:
            continue  # no per-game config
        cfg["input_config"] = pads
        with open(path + ".tmp", "w") as f:
            json.dump(cfg, f, indent=2)
        os.replace(path + ".tmp", path)


if __name__ == "__main__":
    main()

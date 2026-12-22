"""Finds `fuser -k` calls that reach every open TCP connection. guard-git.py runs this, on every machine.

fuser reads port 0, a blank local port and 65536 as "any", so `fuser -k 0/tcp` kills each process with a
connection, every Claude session included. A port that is not a plain number or service name counts as one.
Not seen: a script started by its full path, and fuser run from another language.
"""
import os
import re

from shell_commands import SHELLS, Unreadable, steps

WHY = ("fuser with a kill flag on port 0, a blank port or a port only known at run time can kill every process with an "
       "open connection, including every Claude session. Use a literal port number, or kill a pid you started.")
SCRIPT_LIMIT = 200 * 1024
SHELL_VALUES = {"-o", "+o", "-O", "+O", "--rcfile", "--init-file"}


def _one_port(text):
    if group := re.fullmatch(r"\{(\d+(?:(?:,|\.\.)\d+)+)\}", text):  # {3000,3001} and {3000..3005}
        return all(_one_port(port) for port in re.findall(r"\d+", group[1]))
    port = text.split(",")[0]  # local port, remote host, remote port
    return 0 < int(port) < 65536 if re.fullmatch(r"[0-9]+", port) else bool(re.fullmatch(r"[a-z][\w-]*", port))


def _kills_all(args):
    """args: what follows the word fuser."""
    kill, space, targets, take = False, "file", [], False
    for arg in args:
        if take:
            space, take = arg, False
        elif arg.startswith("--"):
            name, equals, value = arg.partition("=")
            kill = kill or name.startswith("--k")
            if name.startswith("--n"):
                space, take = value, not equals
        elif arg.startswith("-"):
            flags, n, value = arg[1:].partition("n")
            kill = kill or "k" in flags
            if n:
                space, take = value, not value
        else:
            targets.append(arg)
    if not kill:
        return False
    for target in targets:
        port, slash, suffix = target.rpartition("/")
        if slash and suffix in ("tcp", "udp"):
            target = port
        elif space not in ("tcp", "udp"):
            continue
        if not _one_port(target):
            return True
    return not targets  # `xargs fuser -k` takes them from a pipe


def _script(words):
    """The script file a command runs, or None."""
    if words[0] in ("source", "."):
        return words[1] if len(words) > 1 else None
    if words[0] not in SHELLS:
        return words[0] if words[0].endswith(".sh") else None
    skip = False
    for word in words[1:]:
        if skip:
            skip = False
        elif re.fullmatch(r"-[a-z]*c[a-z]*", word):
            return None  # the command text was read already
        elif word in SHELL_VALUES or re.fullmatch(r"-[a-z]*o", word):
            skip = True
        elif not word.startswith("-"):
            return word
    return None


def _read(path):
    try:
        if os.path.isfile(path) and os.path.getsize(path) <= SCRIPT_LIMIT:
            with open(path, errors="replace") as file:
                return file.read()
    except OSError:
        return ""
    return ""


def named_in(text):
    """The coarse look, for text the reader cannot split."""
    text = text.replace("\\\n", " ")  # a continued line is one call
    # Two searches per call: one pattern for both takes cubic time. A port or flag that starts the next line counts (xargs input).
    for call in re.findall(r"\bfuser\s([^\n;|&]*(?:\n(?:0+/(?:tcp|udp)|-\w*k|--kill))?)", text):
        if re.search(r"(?<!\S)(-\w*k|--kill)", call) and re.search(r"(?<![\w.])0+/(tcp|udp)", call):
            return WHY
    return None


def _in_text(text, cwd, depth):
    if "fuser" not in text or depth > 4:
        return None
    try:
        return next((why for words, folder in steps(text, cwd) if (why := problem(words, folder, depth + 1))), None)
    except Unreadable:
        return named_in(text)


def problem(words, cwd, depth=0):
    """Why this one command is refused, or None."""
    if words[0] == "fuser":
        return WHY if _kills_all(words[1:]) else None
    if words[0] == "ssh":
        start = next((n for n, word in enumerate(words) if "fuser" in word), len(words))
        return _in_text(" ".join(words[start:]), cwd, depth)
    if script := _script(words):
        return _in_text(_read(os.path.join(cwd, script)), cwd, depth)
    return None

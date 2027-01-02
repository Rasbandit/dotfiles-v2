#!/usr/bin/python3 -Es
"""PreToolUse hook for Bash. Blocks (exit 2) npm, npx, pnpm and yarn where Bun does the same, and says what to type.

Let through: a repo of somebody else, a repo that still has the other tool's lock file (so work there goes on until
it is converted), `npm install -g`, and what only npm does for the registry (`npm publish`, `npm view`).
`node` itself is never blocked: the browser SDK is tested in Node on purpose.

Its own trouble (odd input, a crash, a slow git) lets the command through.
"""
import json
import signal
import sys
from pathlib import Path

from repos import git, is_guarded, slug
from shell_commands import steps

LOCKS = {"npm": ("package-lock.json", "npm-shrinkwrap.json"), "pnpm": ("pnpm-lock.yaml",), "yarn": ("yarn.lock",)}
RUNNERS = {"npx": "npm", "pnpx": "pnpm"}
VALUES = {"--prefix", "-C", "--dir", "--cwd", "-w", "--workspace", "--filter", "-F", "--loglevel"}
INSTALL = {"install", "i", "ci", "clean-install"}
BUN = {
    **dict.fromkeys(INSTALL, "bun install"), "add": "bun add", "uninstall": "bun remove", "remove": "bun remove", "rm": "bun remove",
    "update": "bun update", "run": "bun run", "run-script": "bun run", "test": "bun run test", "t": "bun run test",
    "start": "bun run start", "exec": "bunx", "x": "bunx", "dlx": "bunx", "create": "bun create", "init": "bun init",
}


def plain(words):
    """The words that are not options, and the folder an option names."""
    found, folder, rest = [], None, iter(words)
    for word in rest:
        if word == "--":
            break
        name, equals, value = word.partition("=")
        if name in VALUES:
            value = value if equals else next(rest, "")
            if name in ("--prefix", "-C", "--dir", "--cwd"):
                folder = value
        elif not word.startswith("-"):
            found.append(word)
    return found, folder


def may_stay(tool, folder):
    """Somebody else's repo, or one that is not converted yet."""
    top = git(folder, "rev-parse", "--show-toplevel")
    if top is None:
        return False
    repo = slug(git(folder, "remote", "get-url", "origin"))
    if repo and not is_guarded(repo):
        return True
    here = Path(folder).resolve()
    between = [path for path in (here, *here.parents) if path == Path(top) or Path(top) in path.parents]
    return any((path / lock).is_file() for path in between for lock in LOCKS[tool])


def problem(command, cwd):
    for words, here in steps(command, cwd):
        tool = RUNNERS.get(words[0], words[0])
        if tool not in LOCKS or {"--version", "-v", "--help", "-h"} & set(words[1:2]):
            continue
        args, folder = plain(words[1:])
        action = args[0] if args else ""
        if words[0] in RUNNERS:
            instead = "bunx"
        elif tool == "npm" and (action not in BUN or {"-g", "--global"} & set(words)):
            continue
        else:
            instead = BUN.get(action, "bun install" if not action else f"bun run {action}")
        if action in INSTALL and len(args) > 1:
            instead = "bun add"
        if not may_stay(tool, str(Path(here, folder or "."))):
            return f"we use Bun, not {words[0]}. Use `{instead}` here. In a script of package.json, a workflow or a git hook too."
    return None


def main():
    signal.alarm(5)  # ends the process, which lets the command through
    try:
        call = json.loads(sys.stdin.buffer.read())
        why = problem((call.get("tool_input") or {}).get("command") or "", call.get("cwd") or "/")
    except Exception as error:  # the type only: the message could quote the command, which may hold a token
        print(f"use-bun could not judge this command ({type(error).__name__})", file=sys.stderr)
        return 0
    if why:
        print(f"BLOCKED by use-bun: {why}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

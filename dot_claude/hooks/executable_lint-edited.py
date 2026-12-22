#!/usr/bin/env python3
"""Lints what an agent edited, in whichever repo it edited, when that agent stops.

PostToolUse (Edit|Write|NotebookEdit): remember the app folder of the edited file, per agent.
Stop and SubagentStop: run that folder's own .claude/hooks/lint-changed.sh (or lint-touched.sh).
Exit 2 sends the agent back once with the lint output; the second stop passes, as in the starters.

Why not the repo's own Stop hook: it loads only when the session started in that repo, and it never
fires for subagents. Only the owner's repos run (merge-rules.json), one lint at a time on this machine.
Files written through Bash are not seen.
"""
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from repos import git, guarded

LINTERS = ("lint-changed.sh", "lint-touched.sh")
STATE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "claude-edited"
LIMIT = float(os.environ.get("LINT_EDITED_TIMEOUT", "540"))  # seconds; the settings timeout is 600


def linter(app):
    return next((path for name in LINTERS if (path := Path(app) / ".claude/hooks" / name).is_file()), None)


def app_folder(file):
    """The nearest folder above the file, inside its repo, that has a lint hook."""
    folder = Path(file).parent
    while not folder.is_dir() and folder != folder.parent:
        folder = folder.parent
    top = git(folder, "rev-parse", "--show-toplevel")
    if not top:
        return None
    folder = folder.resolve()
    for app in (folder, *folder.parents):
        if linter(app):
            return app
        if app == Path(top).resolve():
            return None
    return None


def record_of(call):
    name = "-".join(re.sub(r"[^\w-]", "_", call.get(key) or "main") for key in ("session_id", "agent_id"))
    return STATE / name


def remember(call):
    file = call.get("tool_input", {}).get("file_path") or call.get("tool_input", {}).get("notebook_path")
    app = file and app_folder(os.path.join(call.get("cwd") or "", file))
    if not app or not guarded(app):
        return
    record = record_of(call)
    record.parent.mkdir(parents=True, exist_ok=True)
    known = record.read_text().splitlines() if record.exists() else []
    if str(app) not in known:
        with open(record, "a") as out:
            out.write(f"{app}\n")


def fingerprint(app):
    parts = [git(app, *args) or "" for args in (["rev-parse", "HEAD"], ["diff", "HEAD"], ["status", "--porcelain", "-uall"])]
    top = git(app, "rev-parse", "--show-toplevel") or app
    for name in (git(top, "ls-files", "-o", "--exclude-standard") or "").splitlines():  # git diff leaves new files out
        if (file := Path(top) / name).is_file():
            parts.append(f"{name} {file.stat().st_size} {file.stat().st_mtime_ns}")
    return hashlib.sha256("\0".join([str(app), *parts]).encode()).hexdigest()


def lint(app, call):
    """The lint output when it fails, else None. A linter that cannot run is reported, never blocks."""
    passed = STATE / "passed" / hashlib.sha256(str(app).encode()).hexdigest()
    now = fingerprint(app)
    if passed.exists() and passed.read_text() == now:
        return None
    try:
        done = subprocess.run(
            ["nice", "-n", "10", "bash", str(linter(app))],
            input=json.dumps({**call, "cwd": str(app), "stop_hook_active": False}),
            capture_output=True, text=True, timeout=LIMIT, cwd=app, env={**os.environ, "CLAUDE_PROJECT_DIR": str(app)},
        )
    except subprocess.TimeoutExpired:
        print(json.dumps({"systemMessage": f"lint-edited: no answer from {app} in {LIMIT:g} s; CI decides"}))
        return None
    if done.returncode == 2:
        return f"lint failed in {app}:\n" + (done.stderr + done.stdout)[-6000:]
    if done.returncode:
        print(json.dumps({"systemMessage": f"lint-edited: the linter in {app} could not run (exit {done.returncode}); CI decides"}))
        return None
    passed.parent.mkdir(parents=True, exist_ok=True)
    passed.write_text(now)
    return None


def stop(call):
    record = record_of(call)
    if call.get("stop_hook_active") or not record.exists():
        return 0
    apps = [Path(line) for line in record.read_text().splitlines()]
    own = os.environ.get("CLAUDE_PROJECT_DIR")
    if call["hook_event_name"] == "Stop" and own:
        apps = [app for app in apps if app != Path(own).resolve()]  # its own Stop hook lints that one
    with open(STATE / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        failures = [out for app in apps if linter(app) and (out := lint(app, call))]
    if failures:
        print("\n\n".join(failures) + "\nFix this before you stop.", file=sys.stderr)
        return 2
    return 0


def main():
    call = json.load(sys.stdin)
    if call.get("hook_event_name") == "PostToolUse":
        remember(call)
        return 0
    return stop(call)


if __name__ == "__main__":
    sys.exit(main())

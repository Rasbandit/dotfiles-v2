#!/usr/bin/python3 -Es
"""Lints what an agent edited, in whichever repo it edited, when that agent stops.

PostToolUse (Edit|Write|NotebookEdit): remember the app folder of the edited file, per agent.
Stop and SubagentStop: run that folder's own .claude/hooks/lint-changed.sh (or lint-touched.sh).
Exit 2 sends the agent back once with the lint output; the second stop passes, as in the starters.

Why not the repo's own Stop hook: it loads only when the session started in that repo, and it never
fires for subagents. Only the owner's repos run (merge-rules.json), one lint at a time on this machine.
Files written through Bash are not seen. One time limit covers the wait for other agents' lints and all of
this agent's; when it runs out the agent may stop and CI decides.
"""
import fcntl
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from repos import git, guarded

LINTERS = ("lint-changed.sh", "lint-touched.sh")
STATE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "claude-edited"
LIMIT = float(os.environ.get("LINT_EDITED_TIMEOUT", "540"))  # seconds in all; the settings timeout is 600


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


def passed_file(app):
    return STATE / "passed" / hashlib.sha256(str(app).encode()).hexdigest()


def needs_lint(app):
    if not linter(app):
        return False
    passed = passed_file(app)
    return not passed.exists() or passed.read_text() != fingerprint(app)


class NoAnswer(Exception):
    """The linter could not judge the code. Reported; never blocks."""


def run_linter(app, call, deadline):
    """(exit code, output). Whatever the linter started ends with it, also when this hook is stopped."""
    with tempfile.TemporaryFile() as given, tempfile.TemporaryFile() as output:  # a pipe would wait for helpers left behind
        given.write(json.dumps({**call, "cwd": str(app), "stop_hook_active": False}).encode())
        given.seek(0)
        child = subprocess.Popen(["nice", "-n", "10", "bash", str(linter(app))], stdin=given, stdout=output, stderr=subprocess.STDOUT,
                                 cwd=app, env={**os.environ, "CLAUDE_PROJECT_DIR": str(app)}, start_new_session=True)
        try:
            code = child.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise NoAnswer(f"no answer from {app} in {LIMIT:g} s") from None
        finally:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                child.poll()  # all of it ended by itself
        output.seek(0)
        return code, output.read().decode(errors="replace")


def lint(app, call, deadline):
    """The lint output when it fails, else None."""
    now = fingerprint(app)
    code, output = run_linter(app, call, deadline)
    if code == 2:
        return f"lint failed in {app}:\n" + output[-6000:]
    if code:
        raise NoAnswer(f"the linter in {app} could not run (exit {code})")
    passed_file(app).parent.mkdir(parents=True, exist_ok=True)
    passed_file(app).write_text(now)
    return None


@contextmanager
def lint_turn(deadline):
    """One lint at a time on this machine. The lock goes away with its process, however that ends."""
    with open(STATE / "lock", "w") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise NoAnswer(f"other agents' lints took more than {LIMIT:g} s") from None
                time.sleep(0.2)
        yield


def stop(call):
    record = record_of(call)
    if call.get("stop_hook_active") or not record.exists():
        return 0
    apps = [Path(line) for line in record.read_text().splitlines()]
    own = os.environ.get("CLAUDE_PROJECT_DIR")
    if call["hook_event_name"] == "Stop" and own:
        apps = [app for app in apps if app != Path(own).resolve()]  # its own Stop hook lints that one
    deadline = time.monotonic() + LIMIT
    failures, unknown = [], []
    for app in filter(needs_lint, apps):
        try:
            with lint_turn(deadline):
                failures += filter(None, [lint(app, call, deadline)])
        except NoAnswer as why:
            unknown.append(str(why))
    if failures:
        print("\n\n".join(failures + unknown) + "\nFix this before you stop.", file=sys.stderr)
        return 2
    if unknown:
        print(json.dumps({"systemMessage": f"lint-edited: {'; '.join(unknown)}; CI decides"}))
    return 0


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # so the linter is ended too
    call = json.load(sys.stdin)
    if call.get("hook_event_name") == "PostToolUse":
        remember(call)
        return 0
    return stop(call)


if __name__ == "__main__":
    sys.exit(main())

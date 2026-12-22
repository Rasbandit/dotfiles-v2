import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

CLAUDE = Path(__file__).resolve().parents[2] / "dot_claude"
sys.dont_write_bytecode = True
sys.path.insert(0, str(CLAUDE / "hooks"))

FAKE_GH = '''#!/usr/bin/env python3
"""gh api, answered from $FAKE_GH/state.json. A list under "then" is served one item per call."""
import json, os, re, sys, time
home = os.environ["FAKE_GH"]
args = sys.argv[1:]
assert args[:2] == ["api", "--method"], args
method, path = args[2], args[3]
fields = dict(a.split("=", 1) for a in args[5::2])
state = json.load(open(home + "/state.json"))
with open(home + "/calls", "a") as out:
    out.write(json.dumps([method, path, fields]) + "\\n")
page = int((re.search(r"[?&]page=(\\d+)", path) or [0, 1])[1])
key = method + " " + re.sub(r"[?&](per_page|page|sort|direction)=\\w+", "", path)
if key not in state:
    sys.exit("gh: Not Found (HTTP 404) " + key)
answer = state[key]
if isinstance(answer, dict) and "then" in answer:
    left = answer["then"]
    answer = left[0]
    if len(left) > 1:
        state[key]["then"] = left[1:]
        json.dump(state, open(home + "/state.json", "w"))
if isinstance(answer, dict) and "sleep" in answer:
    time.sleep(answer["sleep"])
if isinstance(answer, dict) and "error" in answer:
    sys.exit(f"gh: {answer['error']}")
if page > 1:
    answer = [] if isinstance(answer, list) else {**answer, "check_runs": []}
print(json.dumps(answer))
'''


def git_run(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
                   check=True, capture_output=True)


@pytest.fixture
def clone(tmp_path):
    """Makes clones that look like the owner's repos: clone(name, owner=..., branch=...)."""

    def make(name="repo", owner="super-randomizer", branch="feat/x", lefthook=False, hooks=False):
        folder = tmp_path / name
        folder.mkdir()
        git_run(folder, "init", "-q", "-b", "main")
        git_run(folder, "commit", "-q", "--allow-empty", "-m", "init")
        git_run(folder, "remote", "add", "origin", f"https://github.com/{owner}/{name}.git")
        git_run(folder, "update-ref", "refs/remotes/origin/main", "HEAD")
        if branch != "main":
            git_run(folder, "checkout", "-q", "-b", branch)
        if lefthook:
            (folder / "lefthook.yml").write_text("extends: [.config/lefthook.yml]\n")
        if hooks:
            hook = folder / ".git/hooks/pre-commit"
            hook.parent.mkdir(exist_ok=True)
            hook.write_text("#!/bin/sh\nlefthook run pre-commit\n")
            hook.chmod(0o755)
        return folder

    return make


@pytest.fixture
def hook(tmp_path):
    """Runs a hook script with a JSON call on stdin."""

    def run(script, env=None, **call):
        return subprocess.run([sys.executable, str(CLAUDE / "hooks" / script)], input=json.dumps(call), capture_output=True, text=True,
                              env={**os.environ, "XDG_CACHE_HOME": str(tmp_path / "cache"), **(env or {})})

    return run

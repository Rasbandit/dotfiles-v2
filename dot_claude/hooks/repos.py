"""What the hooks need to know about a git clone, and whether it is one of the owner's repos."""
import json
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path


@lru_cache
def rules():
    """Read on first use, so a broken file cannot stop a hook that does not need it."""
    return json.loads(Path(os.environ.get("MERGE_RULES") or Path(__file__).resolve().parent.parent / "merge-rules.json").read_text())


def git(folder, *args):
    """Trimmed output, or None when git says no, does not answer, or the folder is gone."""
    try:
        done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, errors="replace", timeout=10)
    except (OSError, ValueError, subprocess.TimeoutExpired):  # ValueError: a name no file can have
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def slug(url):
    """OWNER/REPO of a GitHub address, or None."""
    match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(\.git)?/?$", url or "")
    return match[1] if match else None


def is_guarded(repo):
    return (repo or "").split("/")[0].lower() in [owner.lower() for owner in rules()["guarded_owners"]]


def gh_may_merge(repo):
    """Owners whose merge queue merge-pr cannot use yet."""
    return (repo or "").split("/")[0].lower() in [owner.lower() for owner in rules().get("gh_merge_ok", [])]


def main_is_open(repo):
    """Repos whose own rule is to work on main."""
    return (repo or "").lower() in [name.lower() for name in rules()["push_to_main_ok"]]


def guarded(folder):
    return is_guarded(slug(git(folder, "remote", "get-url", "origin")))

"""What the hooks need to know about a git clone, and whether it is one of the owner's repos."""
import json
import os
import re
import subprocess
from pathlib import Path

RULES = json.loads(Path(os.environ.get("MERGE_RULES") or Path(__file__).resolve().parent.parent / "merge-rules.json").read_text())


def git(folder, *args):
    """Trimmed output, or None when git says no or the folder is gone."""
    try:
        done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, timeout=10)
    except OSError:
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def origin(folder):
    """OWNER/REPO of the clone's GitHub origin, or None."""
    match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(\.git)?/?$", git(folder, "remote", "get-url", "origin") or "")
    return match[1] if match else None


def guarded(folder):
    return (origin(folder) or "").split("/")[0] in RULES["guarded_owners"]

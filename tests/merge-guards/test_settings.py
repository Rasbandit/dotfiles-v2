"""The shared settings must start the hooks in a way that fails open."""
import json
import os

import pytest
from conftest import CLAUDE

HOOKS = json.loads((CLAUDE.parent / ".claude-settings.shared.json").read_text())["hooks"]


def entries(event, script):
    return [(group.get("matcher"), entry) for group in HOOKS[event] for entry in group["hooks"] if script in entry["command"]]


@pytest.mark.parametrize(("event", "script", "matcher", "timeout"), [
    ("PreToolUse", "guard-git.py", "Bash|Monitor", 20),
    ("PreToolUse", "use-bun.py", "Bash|Monitor", 10),
    ("PostToolUse", "lint-edited.py", "Edit|Write|NotebookEdit", 20),
    ("Stop", "lint-edited.py", None, 600),
    ("SubagentStop", "lint-edited.py", None, 600),
])
def test_each_hook_is_started_once_and_fails_open(event, script, matcher, timeout):
    [(found, entry)] = entries(event, script)
    assert (found, entry["timeout"]) == (matcher, timeout)
    assert "onFailure" not in entry
    # `python3 FILE` exits 2 when FILE is missing, which blocks every command; the file itself gives 127
    assert entry["command"] == f"~/.claude/hooks/{script}"
    assert os.access(CLAUDE / "hooks" / f"executable_{script}", os.X_OK)

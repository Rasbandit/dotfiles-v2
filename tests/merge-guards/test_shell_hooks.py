"""The two bash hooks, fed JSON on stdin."""
import json
import os
import subprocess

import pytest
from conftest import CLAUDE


def run(script, text, **env):
    return subprocess.run(["bash", str(CLAUDE / "hooks" / f"executable_{script}")], input=text, capture_output=True, text=True,
                          env={**os.environ, **env}).returncode


@pytest.mark.parametrize("call", [
    {"model": "fable"},
    {"model": "claude-Fable-5"},
    {"script": "agent('x', {model: \"fable\"})"},
    {"script": "agent('x', {model: `claude-fable-5[1m]`})"},
    {"script": "const m = 'fable'\nagent('x', {model: m})"},
])
def test_fable_is_blocked(call):
    assert run("block-fable-subagents.sh", json.dumps({"tool_input": call})) == 2


def test_fable_in_a_script_file_is_blocked(tmp_path):
    (tmp_path / "flow.js").write_text("agent('x', {model: 'fable'})")
    assert run("block-fable-subagents.sh", json.dumps({"tool_input": {"scriptPath": str(tmp_path / "flow.js")}})) == 2


@pytest.mark.parametrize("text", [
    "", "not json", "{}", "[]", '{"tool_input":{"model":null}}', '{"tool_input":{"model":["x"]}}', '{"tool_input":{"model":"opus"}}',
    '{"tool_input":{"scriptPath":"/missing.js"}}', json.dumps({"tool_input": {"script": "agent('never use fable here', {model: 'sonnet'})"}}),
])
def test_other_subagent_calls_pass(text):
    assert run("block-fable-subagents.sh", text) == 0


SSH = "ssh root@10.0.20.214 "


@pytest.mark.parametrize(("host", "command", "code"), [
    ("open-claw", "docker run x", 2),
    ("laptop", "docker run x", 0),
    ("open-claw", SSH + "'docker run --rm x'", 0),
    ("open-claw", SSH + "'docker ps' && docker run x", 2),
    ("open-claw", SSH + "\"$(docker run x)\"", 2),
    ("open-claw", SSH + "'docker run qdrant/qdrant'", 2),
    ("open-claw", "ssh root@10.0.20.201 'docker run x'", 2),
    ("open-claw", "pytest tests/a.py", 0),
])
def test_heavy_work_is_blocked_on_the_shared_vm_only(tmp_path, host, command, code):
    (tmp_path / "uname").write_text(f"#!/bin/sh\necho {host}\n")
    (tmp_path / "uname").chmod(0o755)
    text = json.dumps({"tool_input": {"command": command}})
    assert run("block-heavy-local.sh", text, PATH=f"{tmp_path}:{os.environ['PATH']}") == code

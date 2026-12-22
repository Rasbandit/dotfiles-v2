"""`fuser -k 0/tcp` kills every process with an open connection. Nothing here runs fuser: the hook only reads text."""
import subprocess
import sys

import pytest

from conftest import CLAUDE

KILLS = [
    "fuser -k 0/tcp",
    "sudo /usr/sbin/fuser -ks 00/tcp",
    "fuser 0/udp --kill",
    "fuser -k 8080/tcp 0/tcp",
    "fuser -n tcp -k 0",
    "fuser -kn tcp 0",
    "fuser -k -ntcp 0",
    "fuser -k --namespace=tcp 0",
    "fuser -k /tcp",
    "fuser -k ,,443/tcp",
    "fuser -k 0x0/tcp",
    "fuser -k 65536/tcp",
    "fuser -k {0,1}/tcp",
    "fuser -k $UNSET_PORT/tcp",
    "fuser -k -n tcp \"$UNSET_PORT\"",
    "fuser -k $(cat port)/tcp",
    "fuser -k `cat port`/tcp",
    "P=0; fuser -k $P/tcp",
    "F=fuser; $F -k 0/tcp",
    "for HOME in 0; do fuser -k $HOME/tcp; done",
    "echo 0/tcp | xargs fuser -k",
    "fuser -k \\\n 0/tcp",
    "bash -c 'fuser -k 0/tcp'",
    "bash <<E\nfuser -k 0/tcp\nE",
    "ssh root@host 'cd /x && fuser -k 0/tcp'",
    "ssh root@host fuser -k 0/tcp",
    "grep x y && fuser -k 0/tcp",
    "echo 'open; fuser -k 0/tcp",
    "echo 'open; fuser -k \\\n0/tcp",
    "echo 'open; fuser -k \\\n  0/tcp",
    "echo 'open; fuser 0/tcp \\\n  -k",
    "echo 'open; xargs fuser -k <<E\n0/tcp\nE",
    "bash bad.sh",
    "bash -euo pipefail bad.sh",
    "cd sub && sh ../bad.sh",
    "source bad.sh",
    "./bad.sh",
    "bash calls-bad.sh",
]
FINE = [
    "fuser 0/tcp",
    "fuser -k 8080/tcp 2>/dev/null || true",
    "fuser -k 10/tcp # not 0/tcp",
    "fuser -k http/tcp",
    "fuser -k {3000,3001}/tcp",
    "fuser -k -n tcp 8000 8080",
    "fuser -k -KILL 8080/tcp; curl localhost:$UNSET_PORT/tcp",
    "P=4000; fuser -k $P/tcp",
    "fuser -k /mnt/disk0",
    "cd x && git commit -m 'block fuser -k 0/tcp'",
    "git commit -F - <<'EOF'\nblock fuser -k 0/tcp\nEOF",
    "gh pr comment 4 --body 'blocks fuser -k 0/tcp'",
    "grep -rn 'fuser -k 0/tcp' . | head",
    "bash mention.sh",
    "bash missing.sh",
    "bash",
]


@pytest.fixture
def judge(hook, tmp_path, monkeypatch):
    monkeypatch.delenv("UNSET_PORT", raising=False)
    (tmp_path / "sub").mkdir()
    (tmp_path / "bad.sh").write_text("#!/bin/bash\nfuser -k 0/tcp\n")
    (tmp_path / "calls-bad.sh").write_text("# stops fuser users\nbash bad.sh\n")
    (tmp_path / "mention.sh").write_text("# fuser -k 0/tcp\necho 'fuser -k 0/tcp'\n")
    return lambda command: hook("executable_guard-git.py", tool_name="Bash", cwd=str(tmp_path), tool_input={"command": command})


@pytest.mark.parametrize("command", KILLS)
def test_a_kill_on_any_port_is_blocked_on_every_machine(judge, command):
    done = judge(command)
    assert (done.returncode, "Claude session" in done.stderr) == (2, True), done.stderr


@pytest.mark.parametrize("command", FINE)
def test_other_commands_pass(judge, command):
    done = judge(command)
    assert (done.returncode, done.stderr) == (0, "")


@pytest.mark.parametrize("text", ["fuser -k " * 2000, "fuser " * 3000 + "-k " * 3000], ids=["pairs", "runs"])
def test_unreadable_text_that_repeats_fuser_is_judged_in_linear_time(text):
    """In a process of its own: the slow pattern ran for more than 25 seconds, past the hook's time limit."""
    code = f"import sys; sys.path.insert(0, {str(CLAUDE / 'hooks')!r}); import port_kill; print(port_kill.named_in(sys.stdin.read()))"
    done = subprocess.run([sys.executable, "-B", "-c", code], input="echo ' " + text, capture_output=True, text=True, timeout=5)
    assert done.stdout == "None\n", done.stderr

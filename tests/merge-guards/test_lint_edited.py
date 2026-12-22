import fcntl
import json
import time

import pytest
from conftest import git_run

LINT = """#!/usr/bin/env bash
cat > "$LINT_LOG.json"; echo ran >> "$LINT_LOG"
[[ ! -e crash ]] || exit 1
[[ ! -e slow ]] || sleep 5
if grep -q bad *.rs; then echo "bad code" >&2; exit 2; fi
"""


@pytest.fixture
def agent(hook, clone, tmp_path):
    log = tmp_path / "log"

    class Agent:
        def repo(self, name="repo", sub=".", script="lint-changed.sh", **options):
            app = clone(name, **options) / sub
            (app / ".claude/hooks").mkdir(parents=True)
            (app / ".claude/hooks" / script).write_text(LINT)
            (app / "a.rs").write_text("good\n")
            return app

        def edit(self, file, agent_id="a1", tool="Edit"):
            done = hook("executable_lint-edited.py", hook_event_name="PostToolUse", tool_name=tool, session_id="s", agent_id=agent_id,
                        cwd="/", tool_input={"file_path": str(file)})
            assert (done.returncode, done.stderr) == (0, "")

        def stop(self, event="SubagentStop", agent_id="a1", active=False, **env):
            return hook("executable_lint-edited.py", env={"LINT_LOG": str(log), "CLAUDE_PROJECT_DIR": "/nowhere", **env}, hook_event_name=event,
                        session_id="s", agent_id=agent_id, stop_hook_active=active, cwd="/")

        def runs(self):
            return log.read_text().count("ran") if log.exists() else 0

    return Agent()


def test_subagent_is_sent_back_with_the_lint_output(agent, tmp_path):
    app = agent.repo()
    (app / "a.rs").write_text("bad\n")
    agent.edit(app / "a.rs")
    done = agent.stop()
    assert done.returncode == 2 and "bad code" in done.stderr
    assert json.loads((tmp_path / "log.json").read_text())["cwd"] == str(app)
    assert agent.stop(active=True).returncode == 0  # the second stop passes


def test_passing_code_is_linted_once(agent):
    app = agent.repo()
    agent.edit(app / "a.rs")
    assert agent.stop().returncode == 0
    assert agent.stop().returncode == 0
    assert agent.runs() == 1
    (app / "a.rs").write_text("bad\n")
    assert agent.stop().returncode == 2


def test_nothing_edited_or_edited_by_another_agent(agent):
    app = agent.repo()
    assert agent.stop().returncode == 0
    (app / "a.rs").write_text("bad\n")
    agent.edit(app / "a.rs", agent_id="a2")
    assert agent.stop(agent_id="a1").returncode == 0
    assert agent.runs() == 0


def test_main_session_skips_only_its_own_project(agent):
    app = agent.repo()
    (app / "a.rs").write_text("bad\n")
    agent.edit(app / "a.rs", agent_id=None)
    assert agent.stop("Stop", agent_id=None, CLAUDE_PROJECT_DIR=str(app)).returncode == 0
    assert agent.stop("Stop", agent_id=None).returncode == 2


def test_app_in_a_subfolder_and_the_other_script_name(agent):
    app = agent.repo("mono", sub="web", script="lint-touched.sh")
    (app / "src").mkdir()
    (app / "a.rs").write_text("bad\n")
    agent.edit(app / "src/new.rs", tool="Write")
    assert "mono/web" in agent.stop().stderr


def test_other_peoples_repos_never_run(agent, tmp_path):
    app = agent.repo("theirs", owner="someone")
    (app / "a.rs").write_text("bad\n")
    agent.edit(app / "a.rs")
    agent.edit(tmp_path / "loose.txt")
    assert agent.stop().returncode == 0
    assert agent.runs() == 0


@pytest.mark.parametrize("trouble", ["crash", "slow"])
def test_a_linter_that_cannot_run_says_so_and_does_not_block(agent, trouble):
    app = agent.repo()
    (app / trouble).write_text("")
    agent.edit(app / "a.rs")
    done = agent.stop(LINT_EDITED_TIMEOUT="1")
    assert done.returncode == 0 and "CI decides" in json.loads(done.stdout)["systemMessage"]


def test_a_removed_worktree_is_ignored(agent, tmp_path):
    app = agent.repo()
    agent.edit(app / "a.rs")
    app.rename(tmp_path / "gone")
    assert agent.stop().returncode == 0


def test_nothing_to_lint_does_not_wait_for_another_agents_lint(agent, tmp_path):
    app, done_app = agent.repo(), agent.repo("done")
    agent.edit(app / "a.rs", agent_id=None)
    agent.edit(done_app / "a.rs")
    assert agent.stop().returncode == 0
    with open(tmp_path / "cache/claude-edited/lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        start = time.monotonic()
        assert agent.stop("Stop", agent_id=None, CLAUDE_PROJECT_DIR=str(app)).returncode == 0  # its own hook lints that one
        assert agent.stop().returncode == 0  # passed already
        assert time.monotonic() - start < 3


def test_the_wait_for_another_agents_lint_ends(agent, tmp_path):
    app = agent.repo()
    agent.edit(app / "a.rs")
    with open(tmp_path / "cache/claude-edited/lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        done = agent.stop(LINT_EDITED_TIMEOUT="1")
    assert done.returncode == 0 and "CI decides" in json.loads(done.stdout)["systemMessage"]


def test_a_stopped_lint_leaves_nothing_running(agent, tmp_path):
    app = agent.repo()
    (app / ".claude/hooks/lint-changed.sh").write_text(f"(sleep 2; touch {tmp_path}/survivor)\n")
    agent.edit(app / "a.rs")
    assert "CI decides" in agent.stop(LINT_EDITED_TIMEOUT="0.5").stdout
    time.sleep(2.5)
    assert not (tmp_path / "survivor").exists()


def test_a_helper_left_behind_by_the_linter_does_not_hold_the_agent(agent):
    app = agent.repo()
    (app / ".claude/hooks/lint-changed.sh").write_text("sleep 8 &\nexit 0\n")
    agent.edit(app / "a.rs")
    start = time.monotonic()
    assert agent.stop().returncode == 0
    assert time.monotonic() - start < 5


def test_two_linters_in_trouble_give_one_message(agent):
    for name in ("one", "two"):
        app = agent.repo(name)
        (app / "crash").write_text("")
        agent.edit(app / "a.rs")
    message = json.loads(agent.stop().stdout)["systemMessage"]
    assert "one" in message and "two" in message


def test_a_changed_file_that_is_not_utf8_is_linted(agent):
    app = agent.repo()
    git_run(app, "add", "-A")
    git_run(app, "commit", "-qm", "x")
    (app / "a.rs").write_bytes(b"bad caf\xe9\n")
    agent.edit(app / "a.rs")
    assert agent.stop().returncode == 2

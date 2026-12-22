import json

import pytest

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

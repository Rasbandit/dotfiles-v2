import json
import os
import subprocess
import time

import pytest
from conftest import CLAUDE, git_run

from shell_commands import commands

MERGES = [
    "gh pr merge 1 --squash",
    "gh pr merge 1 --squash --match-head-commit abc",
    "gh -R o/r pr merge 1",
    "gh pr -R o/r merge 1",
    "gh pr merge 1 --admin",
    "gh pr merge --auto 1",
    "until gh pr checks 1; do sleep 9; done && gh pr merge 1",
    "timeout 30 gh pr merge 1",
    "FOO=1 env BAR=2 gh pr merge 1",
    "/usr/bin/gh pr merge 1",
    "bash -c 'gh pr merge 1'",
    "bash -lc \"gh pr merge 1\"",
    "eval 'gh pr merge 1'",
    "bash <<'EOF'\ngh pr merge 1\nEOF",
    "out=$(gh pr merge 1)",
    "echo \"$(gh pr merge 1)\"",
    "echo `gh pr merge 1`",
    "echo 1 | xargs -n 1 gh pr merge",
    "for n in 1 2; do gh pr merge $n --squash; done",
    "if true; then gh pr merge 1; fi",
    "merge_it() { gh pr merge 1; }; merge_it",
    "gh pr \\\n  merge 1",
    "gh api -X PUT repos/$R/pulls/337/merge -f merge_method=squash -f sha=$SHA",
    "gh api --method=PUT repos/o/r/pulls/1/merge",
    "gh api repos/o/r/pulls/1/merge -XPUT",
    "gh api repos/o/r/merges -f base=main -f head=x",
    "gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"x\"}) { clientMutationId } }'",
    "gh api graphql -f query='mutation { enablePullRequestAutoMerge(input: {}) { clientMutationId } }'",
    "curl -X PUT -H \"Authorization: Bearer $T\" https://api.github.com/repos/o/r/pulls/1/merge",
    "gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=abc",
    "gh api -X PUT repos/o/r/contents/a.txt -f message=x -f content=eA==",
]
QUOTES = [
    "echo 'gh pr merge 1'",
    "git log --grep 'gh pr merge'",
    "grep -rn \"gh pr merge\" .",
    "rg 'pulls/.*/merge' docs",
    "gh pr comment 1 --body 'do not use gh pr merge; use merge-pr'",
    "gh pr create --title x --body \"$(cat <<'EOF'\nRun gh pr merge 1 never.\nIt's fine\nEOF\n)\"",
    "cat > notes.md <<'EOF'\ngh pr merge 1\nEOF",
    "# gh pr merge 1\nls",
    "gh pr merge --help",
    "gh pr view 1; gh pr checks 1",
    "gh api repos/o/r/pulls/1/merge",
    "gh api repos/o/r/pulls/1 --jq .merged",
    "gh api -X POST repos/o/r/issues/1/comments -f body='gh pr merge'",
    "gh api graphql -f query='{ viewer { login } }'",
    "~/.claude/bin/merge-pr o/r 1",
    "python3 -c 'print(\"gh pr merge\")'",
    "awk '{print $1}' <<< 'gh pr merge 1'",
    "git merge origin/main",
    "gh api -X PUT repos/o/r/contents/a.txt -f branch=docs/x -f message=x",
]


def bash(hook, command, cwd):
    return hook("executable_guard-git.py", tool_name="Bash", cwd=str(cwd), tool_input={"command": command})


@pytest.mark.parametrize("command", MERGES)
def test_blocks_other_ways_to_merge(hook, tmp_path, command):
    done = bash(hook, command, tmp_path)
    assert done.returncode == 2, done.stderr
    assert "BLOCKED by guard-git" in done.stderr


@pytest.mark.parametrize("command", QUOTES)
def test_leaves_quoted_words_and_reads_alone(hook, tmp_path, command):
    done = bash(hook, command, tmp_path)
    assert (done.returncode, done.stderr) == (0, "")


def test_unreadable_command_that_names_a_merge_is_blocked(hook, tmp_path):
    assert bash(hook, "gh pr merge 1 --subject 'oops", tmp_path).returncode == 2
    assert bash(hook, "echo 'oops", tmp_path).returncode == 0


def test_commands_reads_like_bash():
    assert commands("a 'b c' \"d $x\" >f 2>&1 && time e # f") == [["a", "b c", "d $x"], ["e"]]


@pytest.mark.parametrize("command", [
    "git push origin main", "git push -q origin HEAD:main", "git push origin +HEAD:refs/heads/main", "git push --force origin main",
    "git push origin feat/x:main", "git push --all", "git push origin feat/x main",
])
def test_blocks_push_to_main(hook, clone, command):
    done = bash(hook, command, clone())
    assert done.returncode == 2 and "straight to main" in done.stderr


@pytest.mark.parametrize("command", ["git push", "git push origin HEAD", "git push -u origin"])
def test_bare_push_depends_on_the_branch(hook, clone, command):
    assert bash(hook, command, clone("on-main", branch="main")).returncode == 2
    assert bash(hook, command, clone("on-branch")).returncode == 0


def test_push_follows_cd_and_dash_c(hook, clone, tmp_path):
    folder = clone("on-main", branch="main")
    assert bash(hook, f"cd {folder} && git push", tmp_path).returncode == 2
    assert bash(hook, f"git -C {folder} push", tmp_path).returncode == 2


@pytest.mark.parametrize("command", [
    "git push -u origin feat/x", "git push origin feat/main", "git push origin main:feat/copy", "git push --dry-run origin main",
    "git push origin --tags", "git commit --allow-empty -m 'git push origin main'",
])
def test_allows_other_pushes(hook, clone, command):
    assert bash(hook, command, clone()).returncode == 0


def test_push_to_main_exceptions(hook, clone):
    assert bash(hook, "git push origin main", clone("dotfiles-v2", owner="Rasbandit")).returncode == 0  # its own rule
    assert bash(hook, "git push origin main", clone("other", owner="someone")).returncode == 0
    new = clone("new", branch="main")
    git_run(new, "update-ref", "-d", "refs/remotes/origin/main")
    assert bash(hook, "git push -u origin main", new).returncode == 0  # the first push


@pytest.mark.parametrize("command", ["git commit -m x", "git -c a.b=c commit -m x", "LEFTHOOK=0 git commit -m x", "git add -A && git commit -qm x"])
def test_commit_needs_installed_hooks(hook, clone, command):
    done = bash(hook, command, clone("bare", lefthook=True))
    assert done.returncode == 2 and "lefthook install" in done.stderr
    assert bash(hook, command, clone("set-up", lefthook=True, hooks=True)).returncode == 0


def test_a_hook_git_would_not_run_counts_as_missing(hook, clone):
    folder = clone(lefthook=True, hooks=True)
    (folder / ".git/hooks/pre-commit").chmod(0o644)
    assert bash(hook, "git commit -m x", folder).returncode == 2


def test_commit_names_a_stale_hooks_path(hook, clone):
    folder = clone(lefthook=True, hooks=True)
    git_run(folder, "config", "core.hooksPath", ".githooks")
    done = bash(hook, "git commit -m x", folder)
    assert done.returncode == 2 and "--unset core.hooksPath" in done.stderr


def test_commit_in_a_worktree_uses_the_shared_hooks(hook, clone, tmp_path):
    folder = clone(lefthook=True, hooks=True)
    git_run(folder, "add", "-A")
    git_run(folder, "commit", "-qm", "x", "--no-verify")
    git_run(folder, "worktree", "add", "-q", str(tmp_path / "tree"))
    assert bash(hook, "git commit -m x", tmp_path / "tree").returncode == 0


def test_commit_is_free_elsewhere(hook, clone, tmp_path):
    assert bash(hook, "git commit -m x", clone("no-lefthook")).returncode == 0
    assert bash(hook, "git commit -m x", clone("theirs", owner="someone", lefthook=True)).returncode == 0
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    git_run(fixture, "init", "-q")
    (fixture / "lefthook.yml").write_text("")
    assert bash(hook, "git commit --no-verify -m x", fixture).returncode == 0


def raw(text, **env):
    """Run the way Claude Code does: the file itself, with whatever environment the session has."""
    return subprocess.run([str(CLAUDE / "hooks/executable_guard-git.py")], input=text, capture_output=True, text=True, env={**os.environ, **env}, timeout=30)


def call(command, cwd="/"):
    return json.dumps({"tool_name": "Bash", "cwd": cwd, "tool_input": {"command": command}})


@pytest.mark.parametrize("text", [
    "", "{", '{"tool_name": "Bash", "tool_input": null}', call("git push", "/x\0y"), call("cd '\ud800' && git push"), call('"$(' * 600 + "x" + ')"' * 600),
], ids=["empty", "broken", "null", "nul", "surrogate", "nested"])
def test_input_it_cannot_judge_never_stops_an_agent(text):
    assert raw(text).returncode == 0


def test_a_missing_or_broken_rules_file_never_stops_an_agent(clone, tmp_path):
    (tmp_path / "broken.json").write_text("{")
    for rules in ("/nowhere.json", str(tmp_path / "broken.json")):
        assert raw(call("ls"), MERGE_RULES=rules).returncode == 0
        assert raw(call("git push origin main", str(clone(f"r{len(rules)}"))), MERGE_RULES=rules).returncode == 0
        assert raw(call("gh pr merge 1"), MERGE_RULES=rules).returncode == 2


def test_a_projects_python_settings_do_not_reach_the_hook(tmp_path):
    (tmp_path / "json.py").write_text("raise SystemExit(1)")
    assert raw(call("ls"), PYTHONPATH=str(tmp_path)).returncode == 0
    assert raw(call("ls"), PYTHONHOME="/nowhere").returncode == 0


def test_a_huge_word_is_read_fast():
    start = time.monotonic()
    assert raw(call("echo " + "a" * 2_000_000)).returncode == 0
    assert time.monotonic() - start < 2


def test_a_slow_judgement_gives_up_and_still_sees_a_merge(tmp_path):
    slow = tmp_path / "git"
    slow.write_text("#!/bin/sh\nexec sleep 9\n")
    slow.chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "GUARD_GIT_TIMEOUT": "0.3"}
    start = time.monotonic()
    assert raw(call("git push origin main"), **env).returncode == 0
    assert raw(call("git push origin main; gh pr merge 1"), **env).returncode == 2
    assert time.monotonic() - start < 4


@pytest.mark.parametrize("command", [
    "curl -sX PUT https://api.github.com/repos/o/r/pulls/1/merge", "curl -sXPUT https://api.github.com/repos/o/r/pulls/1/merge",
    "curl --json '{}' https://api.github.com/repos/o/r/merges", "op run --env-file=x -- gh pr merge 1", "function f { gh pr merge 1; }; f",
    "bash -c $'echo it\\'s\\'\\ngh pr merge 1'", "(( x = 1 << 2 ))\ngh pr merge 1",
])
def test_blocks_merges_written_in_less_common_ways(hook, tmp_path, command):
    assert bash(hook, command, tmp_path).returncode == 2


@pytest.mark.parametrize("command", [
    "gh api -X POST repos/o/r/pulls/3/comments -f body='see /pulls/5/merge now'", "gh api repos/o/r/issues/1/comments -f body='x /git/refs/heads/main '",
    "curl -fsSL https://api.github.com/repos/o/r/git/refs/heads/main", "curl -fsS https://api.github.com/repos/o/r/pulls/1/merge",
    "curl -X PUT https://api.github.com/repos/o/r/contents/a -d '{\"branch\": \"docs/x\", \"message\": \"m\"}'",
    "curl -X POST -d 'https://api.github.com/repos/o/r/pulls/1/merge' https://example.com",
    "gh api graphql -f query='mutation { addComment(input: {body: \"mergePullRequest is blocked\"}) { clientMutationId } }'",
    "git commit -m $'don\\'t use\ngh pr merge 1'", "x=$(\n# it's fine\nls)\necho 'gh pr merge 1'",
    "gh api -X PUT repos/Rasbandit/dotfiles-v2/contents/a -f message=x",
])
def test_leaves_mentions_and_reads_in_api_calls_alone(hook, tmp_path, command):
    done = bash(hook, command, tmp_path)
    assert (done.returncode, done.stderr) == (0, "")


def test_push_with_tags_is_still_a_push(hook, clone):
    folder = clone("on-main", branch="main")
    assert bash(hook, "git push origin main --tags", folder).returncode == 2
    assert bash(hook, "git push --tags", folder).returncode == 0


def test_push_is_judged_by_the_remote_it_goes_to(hook, clone, tmp_path):
    folder = clone()
    git_run(folder, "remote", "add", "backup", str(tmp_path / "backup.git"))
    git_run(folder, "remote", "add", "fork", "https://github.com/someone/repo.git")
    for remote in ("backup", "fork", str(tmp_path / "backup.git")):
        assert bash(hook, f"git push {remote} main", folder).returncode == 0
    for url in ("https://github.com/super-randomizer/repo", "git@github.com:Super-Randomizer/repo.git"):
        assert bash(hook, f"git push {url} HEAD:main", folder).returncode == 2


def test_push_follows_subshells_and_variables(hook, clone, tmp_path):
    main, feature = clone("on-main", branch="main"), clone("on-branch")
    assert bash(hook, f"(cd {main} && git status); git push", feature).returncode == 0
    assert bash(hook, f"(cd {feature} && git status); git push", main).returncode == 2
    assert bash(hook, f"WT={main}; cd $WT && git push", tmp_path).returncode == 2
    assert bash(hook, f"WT={main}\ngit -C \"${{WT}}\" push", tmp_path).returncode == 2


@pytest.mark.parametrize("command", [
    "git checkout main && git merge --ff-only feat/x && git push", "git switch main; git push origin HEAD", "cd sub && git checkout main && git push",
    "export B=main; git push origin HEAD:$B", "B=main; git push origin \"$B\"", "G=git; $G push origin main",
    "cd \"$(git rev-parse --show-toplevel)\" && git push origin main", "git checkout -b y; git checkout main; git push",
])
def test_blocks_a_push_after_the_line_itself_moves_to_main(hook, clone, command):
    folder = clone()
    (folder / "sub").mkdir()
    assert bash(hook, command, folder).returncode == 2


@pytest.mark.parametrize("command", [
    "git checkout -b fix/y && git push -u origin HEAD", "git switch -c fix/y && git commit --allow-empty -m x && git push -u origin HEAD",
    "git checkout feat/old && git push", "git checkout main && git pull && git checkout -b fix/y && git push -u origin HEAD",
])
def test_a_branch_made_on_the_same_line_may_be_pushed(hook, clone, command):
    folder = clone("on-main", branch="main")
    git_run(folder, "branch", "feat/old")
    assert bash(hook, command, folder).returncode == 0


@pytest.mark.parametrize("command", [
    "git checkout -qb fix/y origin/main", "git switch -qc fix/y", "git checkout --track origin/feat/r", "git fetch && git switch feat/new",
])
def test_short_ways_to_reach_a_branch_are_followed(hook, clone, command):
    folder = clone("on-main", branch="main")
    assert bash(hook, f"{command} && git push -u origin HEAD", folder).returncode == 0


def test_dash_goes_back_to_the_branch_the_line_left(hook, clone):
    feature, main = clone(), clone("on-main", branch="main")
    git_run(main, "branch", "feat/old")
    assert bash(hook, "git checkout main && git pull; git checkout - && git push", feature).returncode == 0
    assert bash(hook, "git checkout feat/old && git checkout - && git push", main).returncode == 2


def test_restoring_a_file_does_not_change_the_branch(hook, clone):
    folder = clone("on-main", branch="main")
    for command in ("git checkout notes.txt && git push", "git checkout feat/z -- notes.txt && git push"):
        assert bash(hook, command, folder).returncode == 2


def test_variables_do_not_hide_a_merge(hook, tmp_path):
    for command in ("API=https://api.github.com; curl -X PUT $API/repos/o/r/pulls/1/merge", "M=merge; gh pr $M 1"):
        assert bash(hook, command, tmp_path).returncode == 2


def test_unreadable_merges_with_a_repo_option_or_graphql_are_blocked(hook, tmp_path):
    for command in ("gh pr -R o/r merge 1; echo 'oops", "gh api graphql -f query='mutation { mergePullRequest(input: {}) { x } }'; echo 'oops"):
        assert bash(hook, command, tmp_path).returncode == 2


@pytest.mark.parametrize("name", ["ayn-thor-setup", "interview-copilot"])  # the first is the repo of the android-gaming folder
def test_repos_that_work_on_main(hook, clone, name):
    assert bash(hook, "git push origin main", clone(name, owner="Rasbandit")).returncode == 0


@pytest.mark.parametrize("command,code", [
    ("gh pr merge 1", 0),
    ("gh pr merge 1 --squash --match-head-commit abc", 0),
    ("cd ../elsewhere && gh pr merge 1 -R engram-app/engram", 0),
    ("gh pr merge https://github.com/engram-app/Engram/pull/1", 0),
    ("gh pr merge 1 --admin", 2),
    ("gh pr merge 1 --admin=true", 2),
    ("gh pr merge 1 --auto", 2),
    ("gh pr merge 1 -R super-randomizer/rando", 2),
    ("gh pr merge 1 --repo=super-randomizer/rando", 2),
    ("gh pr merge https://github.com/super-randomizer/rando/pull/1", 2),
    ("GH_REPO=super-randomizer/rando gh pr merge 1", 2),
    ("export GH_REPO=super-randomizer/rando; gh pr merge 1", 2),
    ("gh api -X PUT repos/engram-app/Engram/pulls/1/merge", 2),
])
def test_owners_with_a_merge_queue_may_use_gh(hook, clone, command, code):
    clone("elsewhere")
    assert bash(hook, command, clone("Engram", owner="engram-app")).returncode == code


@pytest.mark.parametrize("command,code", [
    ("gh pr merge 1 -R super-randomizer/rando --body https://github.com/engram-app/Engram/pull/1", 2),
    ("gh pr merge 1 -b -Rengram-app/Engram -R super-randomizer/rando", 2),
    ("gh pr merge 1 -R engram-app/Engram -R super-randomizer/rando", 2),
    ("gh pr merge 1 -dR super-randomizer/rando", 2),
    ("gh pr merge 1 -sdRsuper-randomizer/rando", 2),
    ("gh pr merge https://github.com/super-randomizer/rando/pull/1 -R engram-app/Engram", 2),
    ("gh pr merge http://github.com/super-randomizer/rando/pull/1", 2),
    ("gh pr merge https://www.GitHub.com/super-randomizer/rando/pull/1", 2),
    ("echo https://github.com/super-randomizer/rando/pull/1 | xargs gh pr merge", 2),
    ("for u in https://github.com/super-randomizer/rando/pull/1; do gh pr merge $u; done", 2),
    ("cd ../elsewhere && gh pr merge 1", 2),
    ("cd $UNKNOWN_FOLDER && gh pr merge 1", 2),
    ("env -C ../elsewhere gh pr merge 1", 2),
    ("pushd ../elsewhere; pushd ../Engram; popd; gh pr merge 1", 2),
    ("gh pr merge 1 -b --help --admin", 2),
    ("gh pr merge 1 -s --auto", 2),
    ("gh pr merge 1 -R github.com/engram-app/Engram", 0),
    ("gh pr merge 1 -b 'not --admin' -t --auto", 0),
    ("for n in 1 2; do gh pr merge $n; done", 0),
    ("cd ../elsewhere; cd ../Engram && gh pr merge 1", 0),
])
def test_a_merge_queue_owner_does_not_open_other_repos(hook, clone, command, code):
    clone("elsewhere")
    assert bash(hook, command, clone("Engram", owner="engram-app")).returncode == code


def test_a_fork_with_another_upstream_is_not_open(hook, clone):
    folder = clone("Engram", owner="engram-app")
    git_run(folder, "remote", "add", "upstream", "https://github.com/super-randomizer/rando.git")
    assert bash(hook, "gh pr merge 1", folder).returncode == 2


@pytest.mark.parametrize("command", [
    "GIT_DIR=../elsewhere/.git gh pr merge 1",
    "F='--admin --squash'; gh pr merge 1 $F",
    "F='-s --auto'; gh pr merge 1 $F",
])
def test_variables_do_not_hide_a_merge(hook, clone, command):
    clone("elsewhere")
    assert bash(hook, command, clone("Engram", owner="engram-app")).returncode == 2


def test_the_repo_set_with_gh_set_default_counts(hook, clone):
    folder = clone("Engram", owner="engram-app")
    git_run(folder, "config", "remote.origin.gh-resolved", "base")
    assert bash(hook, "gh pr merge 1", folder).returncode == 0
    git_run(folder, "config", "remote.origin.gh-resolved", "super-randomizer/rando")
    assert bash(hook, "gh pr merge 1", folder).returncode == 2


def test_a_merge_queue_owner_keeps_the_other_guards(hook, clone):
    folder = clone("Engram", owner="engram-app", lefthook=True)
    assert bash(hook, "git push origin main", folder).returncode == 2
    assert bash(hook, "git commit -m x", folder).returncode == 2

import fcntl
import importlib.util
import json
import os
import subprocess
import sys
from importlib.machinery import SourceFileLoader

import pytest
from conftest import CLAUDE, FAKE_GH

SCRIPT = CLAUDE / "bin/executable_merge-pr"
HEAD, OLD, MAIN = "a" * 40, "b" * 40, "c" * 40
R = "repos/o/r"


def run(name, conclusion="success", id=1, status="completed", at="2026-01-01T00:00:00Z", suite=1):
    return {"check_suite": {"id": suite}, "name": name, "conclusion": conclusion if status == "completed" else None, "status": status, "id": id, "completed_at": at}


def checks(*runs):
    return {"check_runs": list(runs)}


def workflow(path="ci.yml", conclusion="success", id=1, status="completed", event="pull_request"):
    """A workflow run; its id is also its check suite."""
    return {"id": id, "check_suite_id": id, "path": ".github/workflows/" + path, "event": event, "status": status,
            "conclusion": conclusion if status == "completed" else None}


def workflows(*runs):
    return {"workflow_runs": list(runs)}


def review(word="APPROVE", sha=HEAD, extra="", id=1, who="OWNER", at="2026-01-01T00:00:00Z"):
    return {"id": id, "created_at": at, "author_association": who, "body": f"ADVERSARIAL REVIEW: {word} @ {sha}\n\n{extra}"}


def changed(path="src/a.rs", patch="@@\n+let a = 1;", status="modified", **more):
    return {"filename": path, "patch": patch, "status": status, "changes": 1, **more}


class GitHub:
    """A mergeable pull request, o/r#7. Tests change one thing."""

    def __init__(self, home):
        self.home = home
        self.pull = {
            "number": 7, "title": "feat: x", "state": "open", "merged": False, "draft": False, "mergeable": True, "merged_at": None,
            "user": {"type": "User", "login": "me"}, "head": {"sha": HEAD, "ref": "feat/x"}, "merge_commit_sha": "d" * 40,
            "base": {"ref": "main", "repo": {"default_branch": "main"}},
        }
        self.rules = {"guarded_owners": ["o"], "push_to_main_ok": [], "prose": r"\.md$", "repos": {"o/r": {"jobs": [{"name": "test"}]}}}
        self.state = {
            "GET " + R: {"full_name": "o/r", "default_branch": "main"},
            f"GET {R}/pulls/7": self.pull,
            f"GET {R}/pulls/7/files": [changed()],
            f"GET {R}/commits/{HEAD}/check-runs": checks(run("test")),
            **{f"GET {R}/actions/runs?head_sha={sha}": workflows() for sha in (HEAD, OLD, MAIN)},
            f"GET {R}/commits/{HEAD}/status": {"total_count": 0, "state": "pending"},
            f"GET {R}/issues/7/comments": [review()],
            f"GET {R}/issues/7/events": [],
            f"GET {R}/commits/main": {"sha": MAIN},
            f"GET {R}/commits?sha=main": [{"sha": MAIN, "commit": {"message": "feat: x"}}],
            f"GET {R}/commits/{MAIN}/check-runs": checks(run("test")),
            f"PUT {R}/pulls/7/merge": {"merged": True, "sha": "d" * 40},
            f"POST {R}/issues/7/comments": {},
        }

    def __setitem__(self, key, value):
        self.state[key if " " in key else f"GET {R}/{key}"] = value

    def __call__(self, *args, **env):
        done = self.start(*args, **env)
        out, err = done.communicate(timeout=30)
        self.out = out + err
        return done.returncode

    def start(self, *args, **more):
        (self.home / "state.json").write_text(json.dumps(self.state))
        (self.home / "rules.json").write_text(json.dumps(self.rules))
        gh = self.home / "bin/gh"
        gh.parent.mkdir(exist_ok=True)
        gh.write_text(FAKE_GH)
        gh.chmod(0o755)
        empty = self.home / "empty.git"  # a remote that knows none of the made-up commits
        if "MERGE_PR_GIT_URL" not in more and not empty.exists():
            subprocess.run(["git", "init", "-q", "--bare", str(empty)], check=True)
            subprocess.run(["git", "-C", str(empty), "config", "uploadpack.allowAnySHA1InWant", "true"], check=True)
        env = {**os.environ, "PATH": f"{gh.parent}:{os.environ['PATH']}", "FAKE_GH": str(self.home), "MERGE_PR_POLL": "0.05",
               "MERGE_PR_GIT_URL": f"file://{empty}", "MERGE_RULES": str(self.home / "rules.json"), "XDG_CACHE_HOME": str(self.home / "cache"), **more}
        return subprocess.Popen([sys.executable, str(SCRIPT), *(args or ("o/r", "7"))], env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def writes(self):
        calls = [json.loads(line) for line in (self.home / "calls").read_text().splitlines()]
        return [(method, path.split("/r/")[1], fields) for method, path, fields in calls if method != "GET"]

    def refuses(self, *words, args=()):
        assert self(*args) == 1, self.out
        assert self.writes() == []
        for word in words:
            assert word in self.out


@pytest.fixture
def github(tmp_path):
    return GitHub(tmp_path)


def test_merges_the_reviewed_commit(github):
    assert github() == 0, github.out
    assert github.writes() == [("PUT", "pulls/7/merge", {"sha": HEAD, "merge_method": "squash"})]
    assert f"MERGED o/r#7 feat: x @ {HEAD}" in github.out


def test_check_changes_nothing(github):
    assert github("--check", "o/r", "7") == 0
    github["issues/7/comments"] = []
    assert github("--check", "o/r", "7") == 1 and "would refuse: no ADVERSARIAL" in github.out
    assert github.writes() == []


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "timed_out", "action_required"])
def test_refuses_red(github, conclusion):
    github[f"commits/{HEAD}/check-runs"] = checks(run("test"), run("extra", conclusion))
    github.refuses("check is red: extra")


def test_a_later_skipped_run_does_not_hide_a_red_one(github):
    github[f"commits/{HEAD}/check-runs"] = checks(run("test", "failure", 1), run("test", "skipped", 2))
    github.refuses("check is red: test")


def test_a_rerun_that_passed_counts(github):
    github[f"commits/{HEAD}/check-runs"] = checks(run("test", "failure", 1), run("test", "success", 2), run("docker", "skipped", 3))
    assert github() == 0


def test_refuses_a_red_commit_status(github):
    github[f"commits/{HEAD}/status"] = {"total_count": 1, "state": "failure"}
    github.refuses("commit status is failure")


def test_a_red_job_is_not_hidden_by_its_namesake_in_another_workflow(github):
    github[f"commits/{HEAD}/check-runs"] = checks(run("test", "failure", 1, suite=1), run("test", "success", 2, suite=2))
    github[f"actions/runs?head_sha={HEAD}"] = workflows(workflow("a.yml", "failure", 1), workflow("b.yml", "success", 2))
    github.refuses("check is red: test")
    github[f"actions/runs?head_sha={HEAD}"] = workflows(workflow("a.yml", "failure", 1), workflow("a.yml", "success", 2))
    assert github() == 0  # the same workflow ran again and passed


def test_a_workflow_between_two_jobs_is_not_finished(github):
    """A job that `needs` another has no check run until that one ends."""
    github[f"actions/runs?head_sha={HEAD}"] = workflows(workflow(status="in_progress"))
    assert github("o/r", "7", "--timeout", "0.002") == 3
    assert ".github/workflows/ci.yml" in github.out and github.writes() == []
    github[f"actions/runs?head_sha={HEAD}"] = workflows(workflow(status="in_progress", event="workflow_dispatch"))
    assert github() == 0  # a benchmark someone started by hand


def test_a_workflow_that_failed_without_a_job_is_red(github):
    github[f"actions/runs?head_sha={HEAD}"] = workflows(workflow("new.yml", "startup_failure"))
    github.refuses("workflow is red: .github/workflows/new.yml (startup_failure)")


def test_waiting_is_cheap(github):
    """GitHub allows 5000 calls an hour for all agents together."""
    github[f"commits/{HEAD}/check-runs"] = {"then": [checks(run("test", status="in_progress"))] * 20 + [checks(run("test"))]}
    assert github() == 0, github.out
    calls = (github.home / "calls").read_text().splitlines()
    assert len(calls) < 20 * 3 + 40


def test_a_silent_github_is_an_error(github):
    github[f"commits/{HEAD}/status"] = {"sleep": 20}
    assert github(MERGE_PR_API_TIMEOUT="0.5") == 2 and github.writes() == []


def test_a_merge_whose_answer_got_lost_is_reported_as_merged(github):
    done = {**github.pull, "merged": True, "state": "closed"}
    github["pulls/7"] = {"then": [github.pull, github.pull, done]}
    github[f"PUT {R}/pulls/7/merge"] = {"error": "Gateway Timeout (HTTP 504)"}
    assert github() == 0 and "MERGED o/r#7" in github.out
    assert len(github.writes()) == 1


def test_code_renamed_to_prose_still_needs_checks(github):
    github["pulls/7/files"] = [changed("docs/a.md", previous_filename="web/a.ts", status="renamed")]
    github.rules["repos"]["o/r"]["jobs"] = [{"name": "web", "when": "^web/"}]
    assert github("--check", "o/r", "7") == 1 and "web (has not started)" in github.out


def test_waits_for_running_and_missing_checks(github):
    github[f"commits/{HEAD}/check-runs"] = {"then": [checks(), checks(run("test", status="in_progress")), checks(run("test"))]}
    assert github() == 0


def test_a_red_check_is_refused_without_waiting_for_the_rest(github):
    github[f"commits/{HEAD}/check-runs"] = checks(run("test", "failure"), run("slow", status="in_progress"))
    github.refuses("check is red: test", args=("o/r", "7", "--timeout", "0.01"))


def test_times_out_when_an_expected_check_never_starts(github):
    github[f"commits/{HEAD}/check-runs"] = checks(run("other"))
    assert github("o/r", "7", "--timeout", "0.002") == 3
    assert "test (has not started)" in github.out and github.writes() == []


def test_refuses_a_skipped_expected_check(github):
    github[f"commits/{HEAD}/check-runs"] = checks(run("test", "skipped"))
    github.refuses("expected check was skipped: test")


def test_expected_checks_follow_the_changed_files(github):
    github.rules["repos"]["o/r"]["jobs"] = [{"name": "web", "when": "^web/"}, {"name": "code", "unless_only": r"\.md$"}]
    github[f"commits/{HEAD}/check-runs"] = checks(run("lint"))
    github["pulls/7/files"] = [changed("README.md")]
    assert github() == 0
    github["pulls/7/files"] = [changed("README.md"), changed("web/a.ts")]
    assert github("--check", "o/r", "7") == 1
    assert "web (has not started)" in github.out and "code (has not started)" in github.out


def test_repo_without_ci(github):
    github.rules["repos"] = {}
    github[f"commits/{HEAD}/check-runs"] = checks()
    assert github() == 0 and "no CI for pull requests" in github.out


def test_repo_with_ci_but_no_checks_yet(github):
    import base64

    github.rules["repos"] = {}
    github[f"commits/{HEAD}/check-runs"] = checks()
    github["contents/.github/workflows?ref=main"] = [{"name": "ci.yml", "path": ".github/workflows/ci.yml"}]
    github["contents/.github/workflows/ci.yml?ref=main"] = {"content": base64.b64encode(b"on:\n  pull_request:\n").decode()}
    assert github("o/r", "7", "--timeout", "0") == 3
    github["contents/.github/workflows/ci.yml?ref=main"] = {"content": base64.b64encode(b"on:\n  workflow_dispatch:\n").decode()}
    assert github() == 0
    github["pulls/7/files"] = [changed("docs.md")]
    assert github() == 0 and "only prose" in github.out


def test_repo_listed_as_having_no_ci(github):
    import base64

    github.rules["repos"] = {}
    github[f"commits/{HEAD}/check-runs"] = checks()
    github["contents/.github/workflows?ref=main"] = [{"name": "ci.yml", "path": ".github/workflows/ci.yml"}]
    github["contents/.github/workflows/ci.yml?ref=main"] = {"content": base64.b64encode(b"on:\n  pull_request:\n").decode()}
    github.rules["no_ci"] = ["o/other"]
    assert github("o/r", "7", "--timeout", "0") == 3
    github.rules["no_ci"] = ["o/r"]
    assert github("o/r", "7", "--check") == 0 and "list this repo as having no CI" in github.out
    github[f"commits/{HEAD}/check-runs"] = checks(run("lint", "failure"))
    github.refuses("check is red: lint")
    github[f"commits/{HEAD}/check-runs"] = checks()
    github["issues/7/comments"] = []
    github.refuses("no ADVERSARIAL REVIEW")


@pytest.mark.parametrize("comments, words", [
    ([], "no ADVERSARIAL REVIEW"),
    ([review(sha=OLD)], "latest review names " + OLD),
    ([review(sha=HEAD[:8])], "write all 40 characters"),
    ([review(sha=HEAD[:8] + "0" * 32)], "latest review names"),
    ([review(), review("REQUEST_CHANGES", id=2)], "latest review says REQUEST_CHANGES"),
    ([review(), review(sha=OLD, id=2)], "latest review names " + OLD),
    ([review(who="NONE")], "no ADVERSARIAL REVIEW"),
    ([review(), {**review(id=2), "body": "ADVERSARIAL REVIEW: REQUEST CHANGES\n\nbad"}], "latest review cannot be read"),
    ([review(), {**review(id=2), "body": f"ADVERSARIAL REVIEW (delta): REJECT @ {HEAD}"}], "latest review cannot be read"),
    ([review(), {**review(id=2), "body": f"## ADVERSARIAL REVIEW: APPROVE|REQUEST_CHANGES @ {HEAD}"}], "latest review cannot be read"),
    ([review("REQUEST_CHANGES"), {**review(id=2), "body": f"> ADVERSARIAL REVIEW: APPROVE @ {HEAD}\n\nNot true."}], "says REQUEST_CHANGES"),
    ([{**review(), "body": f"```\nADVERSARIAL REVIEW: APPROVE @ {HEAD}\n```"}], "no ADVERSARIAL REVIEW"),
    ([{**review(), "body": f"I ran it: ADVERSARIAL REVIEW: APPROVE @ {HEAD}"}], "no ADVERSARIAL REVIEW"),
])
def test_refuses_without_a_current_approval(github, comments, words):
    github["issues/7/comments"] = comments
    github.refuses(words)


BIG = "".join(f"line {n}\n" for n in range(60))


class Repo:
    """A real repository behind o/r#7: `main` moves on after the review, the head is what the test makes of it."""

    def __init__(self, github, folder):
        self.github, self.folder = github, folder
        folder.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")
        self.git("config", "uploadpack.allowFilter", "true")
        self.commit({"src/a.rs": BIG, "src/auth.rs": BIG, "run.sh": "x\n"})
        self.git("checkout", "-q", "-b", "feat")
        self.reviewed = self.commit({"src/a.rs": BIG.replace("line 30\n", "line 30\nnew\n"), "src/b.rs": "b\n"})

    def git(self, *args):
        config = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        return subprocess.run(["git", "-C", str(self.folder), *config, *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files):
        for path, text in files.items():
            (self.folder / path).parent.mkdir(exist_ok=True)
            (self.folder / path).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "x")
        return self.git("rev-parse", "HEAD")

    def move_main(self, files):
        self.git("checkout", "-q", "main")
        self.commit(files)
        self.git("checkout", "-q", "feat")

    def judge(self, extra="", word="APPROVE", **env):
        head, main = self.git("rev-parse", "feat"), self.git("rev-parse", "main")
        self.github.pull["head"]["sha"] = head
        self.github["commits/main"] = {"sha": main}
        self.github["issues/7/comments"] = [review(word, sha=self.reviewed, extra=extra)]
        return self.github("--review", "o/r", "7", MERGE_PR_GIT_URL=f"file://{self.folder}", **env)


@pytest.fixture
def repo(github, tmp_path):
    return Repo(github, tmp_path / "remote")


@pytest.mark.parametrize("how", ["rebase", "merge"])
def test_an_approval_survives_a_newer_base(repo, how):
    repo.move_main({"src/a.rs": "first\n" + BIG, "src/c.rs": "c\n"})  # moves the reviewed lines down
    repo.git(how, "-q", "main")
    assert repo.judge() == 0, repo.github.out
    assert "still stands, the changes are the same" in repo.github.out


def hunk_elsewhere(repo):
    repo.commit({"src/a.rs": BIG.replace("line 40\n", "line 40\nnew\n")})


def script_mode(repo):
    (repo.folder / "run.sh").chmod(0o755)
    repo.commit({})


def symlink(repo):
    (repo.folder / "src/b.rs").unlink()
    (repo.folder / "src/b.rs").symlink_to("auth.rs")
    repo.commit({})


def evil_merge(repo):
    repo.move_main({"src/c.rs": "c\n"})
    repo.git("merge", "-q", "--no-commit", "main")
    repo.commit({"src/auth.rs": "open\n"})


@pytest.mark.parametrize("change, path", [
    (hunk_elsewhere, "src/a.rs"), (script_mode, "run.sh"), (symlink, "src/b.rs"), (evil_merge, "src/auth.rs"),
    (lambda repo: repo.commit({"new file.rs": "x\n"}), "new file.rs"),
])
def test_an_approval_does_not_survive_other_changes(repo, change, path):
    change(repo)
    assert repo.judge() == 1 and f"changed since: {path}" in repo.github.out


def test_a_conflict_with_main_needs_a_new_check(repo):
    repo.move_main({"src/b.rs": "main\n"})
    repo.git("reset", "-q", "--hard", "main")
    repo.commit({"src/b.rs": "both\n"})
    assert repo.judge() == 1 and "cannot redo that merge" in repo.github.out


def test_a_reviewed_commit_that_is_gone_is_no_approval(repo):
    repo.reviewed = "9" * 40
    assert repo.judge() == 1 and "cannot redo that merge" in repo.github.out


def test_the_author_may_change_only_the_files_the_reviewer_listed(repo):
    fixes = "FIX: src/b.rs: off by one\n- FIX: `tests/b two.rs`: typo"
    assert repo.judge(fixes) == 1 and "fixes are not made: src/b.rs, tests/b two.rs" in repo.github.out
    repo.commit({"src/b.rs": "c\n"})
    assert repo.judge(fixes) == 1 and "fixes are not made: tests/b two.rs" in repo.github.out
    repo.commit({"tests/b two.rs": "t\n"})
    assert repo.judge(fixes) == 0, repo.github.out
    assert repo.judge() == 1 and "changed since" in repo.github.out
    repo.commit({"src/c.rs": "c\n"})
    assert repo.judge(fixes) == 1 and "changed since: src/c.rs" in repo.github.out


@pytest.mark.parametrize("before", ["```make x``` fails", "```\nnever closed"])
def test_a_code_block_never_hides_an_unmade_fix(repo, before):
    assert repo.judge(before + "\nFIX: src/b.rs: off by one") == 1
    assert "fixes are not made: src/b.rs" in repo.github.out or "cannot read this line" in repo.github.out


def test_a_listed_fix_does_not_cover_a_rename_or_removal(repo):
    repo.git("mv", "src/auth.rs", "tests.rs")
    repo.commit({})
    assert repo.judge("FIX: tests.rs: add a test") == 1 and "changed since: src/auth.rs" in repo.github.out
    repo.git("reset", "-q", "--hard", "HEAD~1")
    repo.git("rm", "-q", "src/b.rs")
    repo.commit({})
    assert repo.judge("FIX: src/b.rs: off by one") == 1 and "changed since: src/b.rs" in repo.github.out


@pytest.mark.parametrize("extra, words", [
    ("> FIX: src/b.rs: quoted", "changed since"), ("```\nFIX: src/b.rs: fenced\n```", "cannot read this line"),
    ("````\n```\nFIX: src/b.rs: nested\n```\nFIX: src/b.rs: nested\n````", "cannot read this line"),
    ("1. FIX: src/b.rs: numbered", "cannot read this line"), ("+ FIX: src/b.rs: plus", "cannot read this line"),
    ("### FIX: src/b.rs: heading", "cannot read this line"), ("**Fix**: src/b.rs: bold", "cannot read this line"),
    ("FIX: src/b.rs: skip less\nGUARD: src/b.rs: the test cannot run here", "both a FIX and a GUARD"),
    ("FIX:\nsrc/b.rs:\nsplit", "cannot read this line"), ("FIX: .github/workflows/ci.yml: faster", "cannot cover a guard"),
])
def test_fix_lines_that_grant_nothing(repo, extra, words):
    repo.commit({"src/b.rs": "c\n"})
    assert repo.judge(extra) == 1 and words in repo.github.out


def test_it_leaves_the_callers_repository_alone(repo, tmp_path):
    mine = tmp_path / "mine"
    subprocess.run(["git", "init", "-q", str(mine)], check=True)
    before = (mine / ".git/config").read_text()
    repo.commit({"src/b.rs": "c\n"})
    assert repo.judge(GIT_DIR=str(mine / ".git")) == 1 and "changed since: src/b.rs" in repo.github.out
    assert (mine / ".git/config").read_text() == before


def test_a_file_name_that_is_not_utf8_is_named_not_a_crash(repo):
    (repo.folder / os.fsdecode(b"bad\xff.rs")).write_text("x")
    repo.commit({})
    assert repo.judge() == 1 and "changed since: bad\\xff.rs" in repo.github.out


def test_a_refusal_is_never_carried_over(repo):
    repo.commit({"src/b.rs": "c\n"})
    assert repo.judge("FIX: src/b.rs: off by one", "REQUEST_CHANGES") == 1


def test_a_changed_base_branch_needs_a_new_check(github):
    event = {"event": "base_ref_changed", "created_at": "2025-12-31T00:00:00Z"}
    github["issues/7/events"] = [event]
    assert github("--review", "o/r", "7") == 0
    github["issues/7/events"] = [{**event, "created_at": "2026-01-02T00:00:00Z"}]
    github.refuses("base branch changed")


def test_review_mode_leaves_ci_out_but_not_weaker_guards(github):
    github[f"commits/{HEAD}/check-runs"] = checks(run("test", "failure"))
    assert github("--review", "o/r", "7") == 0, github.out
    github["pulls/7/files"] = [changed("lints.toml", "@@\n+clippy.a = \"allow\"")]
    assert github("--review", "o/r", "7") == 1 and "weaker guard: lints.toml" in github.out
    assert github.writes() == []


def test_review_mode_says_when_it_could_not_find_out(github):
    github["issues/7/events"] = {"error": "HTTP 502"}
    assert github("--review", "o/r", "7") == 2


@pytest.mark.parametrize("first_line", [f"**ADVERSARIAL REVIEW: APPROVE @ {HEAD}**", f"ADVERSARIAL REVIEW: APPROVE @ `{HEAD}`"])
def test_reads_a_marked_up_verdict(github, first_line):
    github["issues/7/comments"] = [review("REQUEST_CHANGES"), {**review(id=2), "body": first_line}]
    assert github() == 0


@pytest.mark.parametrize("body", [
    f"ADVERSARIAL REVIEW - REQUEST_CHANGES @ {HEAD}", f"## ADVERSARIAL REVIEW\n\nREQUEST_CHANGES @ {HEAD}", f"Adversarial review: request changes @ {HEAD}",
])
def test_a_later_refusal_in_another_format_still_counts(github, body):
    github["issues/7/comments"] = [review(), {**review(id=2, at="2026-01-02T00:00:00Z"), "body": body}]
    github.refuses("cannot be read")


def test_release_please_needs_no_review(github):
    github["issues/7/comments"] = []
    github.pull["head"]["ref"] = "release-please--branches--main"
    github.refuses("no ADVERSARIAL REVIEW")
    github.pull["user"]["type"] = "Bot"
    assert github() == 0


@pytest.mark.parametrize("change, words", [
    ({"draft": True}, "draft"), ({"mergeable": False}, "conflicts"), ({"state": "closed"}, "is closed"), ({"merged": True}, "is merged"),
])
def test_refuses_an_unready_pull_request(github, change, words):
    github.pull.update(change)
    github.refuses(words)


def test_refuses_when_gates_are_turned_off_by_variable(github):
    github["actions/variables/RUST_STARTER_SKIP_GATES"] = {"value": "lint,test"}
    github.refuses("turns gates off: lint,test")


def test_an_api_error_never_merges(github):
    github["actions/variables/RUST_STARTER_SKIP_GATES"] = {"error": "Forbidden (HTTP 403)"}
    assert github() == 2 and github.writes() == []


def test_refuses_when_main_is_red(github):
    github[f"commits/{MAIN}/check-runs"] = checks(run("test", "failure"), run("Dependabot", "failure"))
    github.refuses("main is red: test at cccccccc", "--main-red-ok")


def test_main_red_override_is_printed_and_posted(github):
    github[f"commits/{MAIN}/check-runs"] = checks(run("test", "failure"))
    assert github("o/r", "7", "--main-red-ok", "this PR fixes the test") == 0
    assert "let through: this PR fixes the test" in github.out
    (method, path, fields), _ = github.writes()
    assert (method, path) == ("POST", "issues/7/comments") and "this PR fixes the test" in fields["body"]
    assert github("o/r", "7", "--main-red-ok", "ok") == 2


def test_the_override_excuses_nothing_else(github):
    github[f"commits/{MAIN}/check-runs"] = checks(run("test", "failure"))
    github[f"commits/{HEAD}/check-runs"] = checks(run("test", "failure"))
    github.refuses("check is red: test", args=("o/r", "7", "--main-red-ok", "this PR fixes the test"))


@pytest.mark.parametrize("newest, code", [
    (checks(run("test", "skipped"), run("tested / decide")), 0),  # main skips what the PR tested
    (checks(run("test", "success"), run("slow", status="queued")), 0),
    (checks(run("test", status="queued")), 3),  # the red job is running again: wait
    (checks(run("other", status="queued")), 1),
    (checks(), 1),
])
def test_newer_commits_on_main_can_clear_an_older_red(github, newest, code):
    github["commits?sha=main"] = [{"sha": OLD}, {"sha": MAIN}]
    github[f"commits/{OLD}/check-runs"] = newest
    github[f"commits/{MAIN}/check-runs"] = checks(run("test", "failure"))
    assert github("o/r", "7", "--timeout", "0.002") == code, github.out


@pytest.mark.parametrize("newest, code", [
    (checks(run("lint")), 1),  # docs only: `test` did not start, so its red run still stands
    (checks(run("lint"), run("test")), 0),
])
def test_a_commit_that_ran_fewer_jobs_does_not_hide_a_red_main(github, newest, code):
    github["commits?sha=main"] = [{"sha": OLD}, {"sha": MAIN}]
    github[f"commits/{OLD}/check-runs"] = newest
    github[f"commits/{MAIN}/check-runs"] = checks(run("lint"), run("test", "failure"))
    assert github("o/r", "7") == code, github.out
    assert code == 0 or "main is red: test at cccccccc" in github.out


def test_a_job_main_never_runs_does_not_block(github):
    github.rules["repos"]["o/r"]["jobs"].append({"name": "commits", "when": "^web/"})
    github["commits?sha=main"] = [{"sha": OLD}, {"sha": MAIN}]
    github[f"commits/{OLD}/check-runs"] = checks(run("test"))
    assert github("o/r", "7") == 0, github.out


@pytest.mark.parametrize("newest, code", [
    (checks(run("rust", "skipped")), 0),  # skipped as a whole: the PR tested this content
    (checks(run("rust")), 1),  # a plain job of that name says nothing about them
    (checks(run("rustfmt", "skipped")), 1),
])
def test_a_skipped_reusable_workflow_clears_an_older_red_of_its_jobs(github, newest, code):
    github.rules["repos"]["o/r"]["jobs"] = [{"name": "rust / test", "when": "^never$"}]
    github["commits?sha=main"] = [{"sha": OLD}, {"sha": MAIN}]
    github[f"commits/{OLD}/check-runs"] = newest
    github[f"commits/{MAIN}/check-runs"] = checks(run("rust / test", "failure"))
    assert github("o/r", "7") == code, github.out
    if code == 0:  # and the older commit was not even asked for
        assert MAIN not in (github.home / "calls").read_text()


def test_the_last_look_asks_again_about_older_commits_of_main(github):
    github["commits?sha=main"] = [{"sha": OLD}, {"sha": MAIN}]
    github[f"commits/{OLD}/check-runs"] = checks(run("lint"))
    # `test` needs `lint`: it has no check run yet at the first look, and is red at the last
    github[f"commits/{MAIN}/check-runs"] = {"then": [checks(run("lint")), checks(run("lint"), run("test", "failure"))]}
    github.refuses("main is red: test at cccccccc")


def test_a_push_while_waiting_stops_the_merge(github):
    moved = {**github.pull, "head": {"sha": OLD, "ref": "feat/x"}}
    github["pulls/7"] = {"then": [github.pull, moved]}
    github[f"commits/{OLD}/check-runs"] = checks(run("test"))
    github[f"commits/{OLD}/status"] = {"total_count": 0, "state": "pending"}
    github.refuses("the head moved from aaaaaaaa to bbbbbbbb")


@pytest.mark.parametrize("error", ["Head branch was modified (HTTP 409)", "Bad Gateway (HTTP 502)"])
def test_github_refusing_the_merge_is_reported(github, error):
    github[f"PUT {R}/pulls/7/merge"] = {"error": error}
    assert github() == 2 and "nothing merged" in github.out
    assert len(github.writes()) == 1  # a write is not repeated


def test_two_merges_in_one_repo_take_turns(github):
    lock = github.home / "cache/merge-pr/o__r.lock"
    lock.parent.mkdir(parents=True)
    with open(lock, "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        waiting = github.start()
        with pytest.raises(subprocess.TimeoutExpired):
            waiting.wait(timeout=2)
        assert github.writes() == []
    assert waiting.wait(timeout=20) == 0


# --- weaker guards --------------------------------------------------------------------------


@pytest.fixture(scope="module")
def tool():
    loader = SourceFileLoader("merge_pr", str(SCRIPT))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("merge_pr", loader))
    loader.exec_module(module)
    return module


PIN = "uses: o/rust-starter/.github/workflows/rust-ci.yml@"
WEAKER = [
    ("src/a.rs", "+#[allow(dead_code)]"), ("src/a.rs", "+    #![allow(clippy::all)]"), ("tests/a.rs", "+#[ignore = \"slow\"]"),
    ("src/a.rs", "+#[cfg_attr(test, allow(unused))]"), ("a.test.ts", "+  it.skip('x', () => {})"), ("a.spec.ts", "+test.describe.only('x', () => {})"),
    ("a.ts", "+// eslint-disable-next-line no-x"), ("a.ts", "+// @ts-expect-error"), ("a.css", "+/* stylelint-disable */"), ("a.py", "+import x  # noqa"),
    ("lints.toml", "+clippy.unwrap_used = \"allow\" # 5"), ("lints.toml", "-clippy.a = \"deny\"\n+clippy.a = \"warn\""),
    (".config/lints.toml", "-clippy.a = \"deny\""), ("Cargo.toml", "-unsafe_code = \"forbid\""),
    ("Cargo.toml", "-a = { level = \"deny\", priority = -1 }\n+a = { level = \"allow\", priority = -1 }"),
    ("clippy.toml", "-too-many-lines-threshold = 100\n+too-many-lines-threshold = 300"), ("clippy.toml", "-max-fn-params-bools = 0"),
    (".config/jscpd.json", "-  \"minTokens\": 50,\n+  \"minTokens\": 90,"), ("web/.size-limit.json", "-\"limit\": \"271 kB\"\n+\"limit\": \"274 kB\""),
    ("lighthouserc.json", "-\"minScore\": 0.9\n+\"minScore\": 0.5"), ("deny.toml", "+  { id = \"RUSTSEC-2026-0001\", reason = \"x\" },"),
    ("web/oxlint-debt.json", "+  \"src/a.ts\","), ("debt.json", "+\"/\": 1"), (".prettierignore", "+src/a.ts"),
    (".github/workflows/ci.yml", "+    continue-on-error: true"), (".github/workflows/ci.yml", "+      - run: just check || true"),
    (".github/workflows/ci.yml", "-coverage-floor: 80\n+coverage-floor: 40"), (".github/workflows/ci.yml", "+  skip-gates: lint"),
    (".github/workflows/ci.yml", "+    if: false"), ("lefthook.yml", "+  run: just lint || true"), (".github/workflows/ci.yml", f"+{PIN}main"),
    (".github/workflows/ci.yml", f"+{PIN}{OLD}"), (".claude/settings.json", "-  \"Bash(LEFTHOOK=0 *)\","),
]
FINE = [
    ("src/a.rs", "+#[expect(dead_code, reason = \"x\")]"), ("src/a.rs", "+// never #[allow(x)] here"), ("src/a.rs", "-#[allow(a)]\n+#[allow(a)]"),
    ("src/a.rs", "-assert_eq!(a, 1);\n+assert_eq!(a, 2);"), ("a.ts", "+items.skip(3).only(x)"), ("docs/x.md", "+use `#[allow(x)]` and it.skip("),
    ("lints.toml", "-clippy.a = \"allow\" # 5"), ("lints.toml", "-clippy.a = \"allow\" # 5\n+clippy.a = \"allow\" # 3"), ("lints.toml", "+clippy.a = \"deny\""),
    ("clippy.toml", "-too-many-lines-threshold = 100\n+too-many-lines-threshold = 80"), ("Cargo.toml", "-serde = \"1.0\"\n+serde = \"1.1\""),
    ("web/oxlint-debt.json", "-  \"src/a.ts\","), (".github/workflows/ci.yml", f"+{PIN}{MAIN}"), (".github/workflows/ci.yml", "+  # continue-on-error: true"),
    (".github/workflows/ci.yml", "+  x=$(grep a b || true)"), (".config/scripts/x.sh", "+n=$(grep -c a b || true)"),
    (".claude/settings.json", "-  \"Bash(x)\"\n+  \"Bash(x)\","),
]


@pytest.mark.parametrize("path, patch", WEAKER)
def test_finds_a_weaker_guard(tool, path, patch):
    found = tool.softened([changed(path, "@@ -1 +1 @@\n" + patch)], pin_ok=lambda starter, ref: ref == MAIN)
    assert [p for p, _ in found] == [path]


@pytest.mark.parametrize("path, patch", FINE)
def test_leaves_ordinary_changes_alone(tool, path, patch):
    assert tool.softened([changed(path, "@@ -1 +1 @@\n" + patch)], pin_ok=lambda starter, ref: ref == MAIN) == []


def test_guard_files_as_a_whole(tool):
    allow = "@@\n+#[allow(a)]"
    assert tool.softened([changed("a.rs", "@@\n-#[allow(a)]"), changed("b.rs", allow)]) == []  # moved
    assert len(tool.softened([changed("a.rs", "@@\n-#[allow(a)]"), changed("b.rs", allow), changed("c.rs", allow)])) == 1
    assert tool.softened([changed(".github/workflows/ci.yml", None, "removed")])[0][1] == "is deleted"
    assert tool.softened([changed("debt.json", None, "removed"), changed("src/a.rs", None, "removed")]) == []
    assert tool.softened([changed("old.yml", None, "renamed", previous_filename=".github/workflows/ci.yml")])
    assert "too large" in tool.softened([changed("src/a.rs", None)])[0][1]
    assert tool.softened([changed("img.png", None)]) == []
    assert tool.softened([changed("lints.toml", "@@\n+clippy.a = \"allow\"", "added")]) == []


@pytest.mark.parametrize("line, passes", [
    ("GUARD: lints.toml: the lint is wrong for generated code", True), ("- GUARD: `lints.toml`: the lint is wrong for generated code", True),
    ("GUARD: lints.toml: ok", False), ("GUARD: clippy.toml: the lint is wrong for generated code", False), ("lints.toml looks fine", False),
])
def test_a_weaker_guard_needs_the_reviewers_reason(github, line, passes):
    github["pulls/7/files"] = [changed("lints.toml", "@@\n+clippy.a = \"allow\"")]
    github["issues/7/comments"] = [review(extra=line)]
    if passes:
        assert github() == 0 and "explained by the reviewer: lints.toml" in github.out
    else:
        github.refuses("weaker guard: lints.toml sets clippy.a to allow", "GUARD: lints.toml: <reason>")


def test_a_reason_from_an_older_review_does_not_count(github):
    github["pulls/7/files"] = [changed("lints.toml", "@@\n+clippy.a = \"allow\"")]
    github["issues/7/comments"] = [review(sha=OLD, extra="GUARD: lints.toml: a long enough reason"), review(id=2)]
    github.refuses("weaker guard: lints.toml")


# --- audit ----------------------------------------------------------------------------------


@pytest.fixture
def merged(github):
    github.pull.update(state="closed", merged=True, merged_at="2026-02-01T00:00:00Z", merge_commit_sha=MAIN)
    github["pulls?state=closed&base=main"] = [github.pull]
    return github


def test_audit_is_quiet_about_a_good_merge(merged):
    assert merged("--audit", "o/r") == 0
    assert "1 merges checked, 0 violations" in merged.out and merged.writes() == []


def test_audit_reports_each_violation(merged):
    merged[f"commits/{HEAD}/check-runs"] = checks(run("lint", "failure"), run("late", at="2026-03-01T00:00:00Z"))
    merged["issues/7/comments"] = [review(at="2026-03-01T00:00:00Z")]  # reviewed after the merge
    merged["commits?sha=main"] = [{"sha": MAIN}, {"sha": OLD, "commit": {"message": "oops\n\nx"}}]
    merged[f"commits/{OLD}/pulls"] = []
    merged["actions/variables/RUST_STARTER_SKIP_GATES"] = {"value": "test"}
    assert merged("--audit", "o/r") == 1
    for words in ("red checks: lint", "after the merge: late", "did not run: test", "no ADVERSARIAL", "no pull request: bbbbbbbb oops", "is set: test", "6 violations"):
        assert words in merged.out


def test_audit_judges_old_merges_by_the_rules_of_their_day(merged):
    merged.rules["repos"]["o/r"]["jobs"] = [{"name": "test"}, {"name": "new", "since": "2026-02-02T00:00:00Z"}]
    merged["pulls/7/files"] = [changed("lints.toml", "@@\n+clippy.a = \"allow\"")]
    assert merged("--audit", "o/r") == 0 and "note: weaker guard: lints.toml" in merged.out
    merged.rules["guard_lines_from"] = "2026-01-15T00:00:00Z"
    assert merged("--audit", "o/r") == 1


def test_audit_accepts_an_approval_that_survived_a_rebase(merged, repo):
    base = repo.git("rev-parse", "main")
    repo.move_main({"src/c.rs": "c\n"})
    repo.git("rebase", "-q", "main")
    merged.pull["base"]["sha"] = repo.git("rev-parse", "main")
    head = merged.pull["head"]["sha"] = repo.git("rev-parse", "feat")
    repo.git("branch", "-f", "main", "feat")  # main holds the pull request by now
    merged["issues/7/comments"] = [review(sha=repo.reviewed)]
    merged[f"commits/{head}/check-runs"] = checks(run("test"))
    merged[f"actions/runs?head_sha={head}"] = workflows()
    merged[f"commits/{head}/status"] = {"total_count": 0, "state": "pending"}
    url = f"file://{repo.folder}"
    assert base != merged.pull["base"]["sha"] and merged("--audit", "o/r", MERGE_PR_GIT_URL=url) == 0, merged.out


def test_audit_shows_overrides(merged):
    merged["issues/7/comments"] = [review(), {**review(id=2), "body": "MERGE OVERRIDE: main was red, merged anyway @ x\n\nfixes it"}]
    assert merged("--audit", "o/r") == 0 and "note: MERGE OVERRIDE" in merged.out


@pytest.mark.parametrize("args", [("o/r",), ("r", "7"), ("--audit", "o/r", "7")])
def test_usage(github, args):
    assert github(*args) == 2

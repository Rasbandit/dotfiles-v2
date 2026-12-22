#!/usr/bin/python3 -Es
"""PreToolUse hook for Bash. Blocks (exit 2):
- every way to merge a pull request except ~/.claude/bin/merge-pr (and plain `gh pr merge` for the owners in gh_merge_ok,
  whose merge queue merge-pr cannot use)
- a push or API write straight to main or master, except in the repos that work on main
- `git commit` in one of the owner's repos whose lefthook hooks are not installed in the clone
- `fuser -k` on port 0 or a port it cannot read (port_kill.py), also inside a script given to a shell and in `ssh`

Quoting these commands is fine: only commands the shell would run count. It stops habits, not intent: a script
file, a gh alias, `ssh`, `find -exec` or text piped into a shell is not seen; `merge-pr --audit` finds that afterwards. Owners and exceptions: ../merge-rules.json.

It runs before every command of every agent, so its own trouble (odd input, a crash, a slow git) lets the
command through unless the text names a merge or a port-zero kill. `-Es` keeps a project's Python settings out.

Switch this and lint-edited.py off, for running sessions too (take the same entries out of the shared settings to keep it off):
  f=~/.claude/settings.json; jq '.hooks[] |= map(select(any(.hooks[]; .command | test("guard-git|lint-edited")) | not))' $f >$f.new && cat $f.new >$f; rm $f.new
"""
import json
import os
import re
import signal
import sys
from pathlib import Path

import port_kill
from repos import gh_may_merge, git, guarded, is_guarded, main_is_open, slug
from shell_commands import Unreadable, steps

MAIN = {"main", "master"}
USE = "Merge with: ~/.claude/bin/merge-pr OWNER/REPO N (it waits for CI, then checks the review and the guards)."


def option(words, *names):
    """The value of an option, written `-X v`, `-Xv`, `--method v` or `--method=v`."""
    for n, word in enumerate(words):
        for name in names:
            if word == name:
                return words[n + 1] if n + 1 < len(words) else ""
            if name.startswith("--") and word.startswith(name + "="):
                return word[len(name) + 1 :]
            if not name.startswith("--") and word.startswith(name) and len(word) > len(name):
                return word[len(name) :]
    return None


GH_VALUES = {"-X", "--method", "-H", "--header", "-f", "-F", "--field", "--raw-field", "--input", "-q", "--jq", "-t", "--template", "--cache",
             "--hostname", "-p", "--preview"}
CURL_VALUES = {"-X", "--request", "-H", "--header", "-d", "--data", "--data-raw", "--data-binary", "--data-ascii", "--data-urlencode", "--json",
               "-F", "--form", "--form-string", "-o", "--output", "-u", "--user", "-A", "--user-agent", "-e", "--referer", "-w", "--write-out",
               "-T", "--upload-file", "-m", "--max-time", "--retry"}
CURL_GROUP = re.compile(r"^-[sSfLkiIvgN#]+(?=[XdFTG])")  # -sX PUT is -s -X PUT


def endpoint(program, words):
    """The address a gh api or curl call goes to; text in a body or header is not one."""
    takes, skip = GH_VALUES if program == "gh" else CURL_VALUES, False
    for word in words:
        if skip:
            skip = False
        elif word in takes:
            skip = True
        elif not word.startswith("-") and (program == "gh" or re.match(r"(https?://)?api\.github\.com/", word)):
            return word
    return ""


def rest_write(program, words):
    """Why a gh api or curl call is refused, or None."""
    if program == "curl":
        words = [CURL_GROUP.sub("-", w) for w in words]
    path, text = endpoint(program, words), " ".join(words)
    if re.search(r"(^|/)graphql$", path):
        if re.search(r"\b(mergePullRequest|enablePullRequestAutoMerge|mergeBranch|enqueuePullRequest)\s*\(", text):
            return f"this merges through GraphQL. {USE}"
        return None
    sends = r"-[fF]|--(raw-)?field|--input" if program == "gh" else r"-[dF]|--(data|json|form)"  # curl -f is --fail
    fields = any(re.match(sends, w) for w in words) and "-G" not in words
    method = (option(words, "-X", "--method", "--request") or ("POST" if fields else "GET")).upper()
    if method == "GET":
        return None
    if re.search(r"/pulls/[^/]+/merge/?(\?|$)|/merges/?(\?|$)", path):
        return f"this merges through the API. {USE}"
    repo = re.search(r"(?:^|/)repos/([^/]+/[^/]+)/", path)
    if repo and main_is_open(repo[1]):
        return None
    if re.search(r"/git/refs/heads/(main|master)/?(\?|$)", path):
        return "this moves main through the API. Open a pull request."
    if "/contents/" in path and method in ("PUT", "DELETE"):
        branch = re.search(r"\bbranch=(\S+)|\"branch\"\s*:\s*\"([^\"]+)", text)
        if not branch or (branch[1] or branch[2]) in MAIN:
            return "this commits to main through the API. Push a branch, name it with -f branch=NAME, and open a pull request."
    return None


MERGE_VALUES = {"-R": "--repo", "-b": "--body", "-F": "--body-file", "-t": "--subject", "-A": "--author-email", "--match-head-commit": "--match-head-commit"}
PULL = re.compile(r"https?://(?:www\.)?github\.com/([^/\s]+/[^/\s]+)/pull/", re.I)
# the merge may run against another repo or folder than this line shows
ELSEWHERE = re.compile(r"GH_REPO|GIT_DIR|\bpopd\b|\benv\s[^\n;|&]*(-\w*C|--chdir)|--working-directory")


def merge_call(rest):
    """(pull request, repo, switches) of `gh pr merge`, read the way gh does: a value is never a switch, and the last -R counts."""
    names, repo, switches, at = [], None, set(), 0
    while at < len(rest):
        word, at = rest[at], at + 1
        if re.match(r"(-[dmrs]+|--[\w-]+)\s", word):  # a variable that holds several switches
            rest, at = word.split() + rest[at:], 0
            continue
        if word.startswith("--"):
            name, equals, value = word.partition("=")
            if name in MERGE_VALUES.values():
                if not equals:
                    value, at = "".join(rest[at : at + 1]), at + 1
                repo = value if name == "--repo" else repo
            else:
                switches.add(name)
        elif word.startswith("-") and len(word) > 1:
            for n, letter in enumerate(word[1:], 2):  # -dR o/r is -d -R o/r
                if "-" + letter in MERGE_VALUES:
                    value = word[n:].removeprefix("=")
                    if not word[n:]:
                        value, at = "".join(rest[at : at + 1]), at + 1
                    repo = value if letter == "R" else repo
                    break
                switches.add("-" + letter)
        else:
            names.append(word)
    return "".join(names[2:3]), repo, switches


def merges_with_gh(pull, repo, folder, command):
    """Whether every repo this merge could go to belongs to an owner in gh_merge_ok."""
    if ELSEWHERE.search(command) or {"GH_REPO", "GIT_DIR"} & set(os.environ):
        return False
    if address := PULL.match(pull):
        return gh_may_merge(address[1])
    if "://" in pull:
        return False
    targets = [] if pull and not re.search(r"[$`]", pull) else PULL.findall(command)  # from a loop or xargs
    if repo:
        targets.append(re.sub(r"^(https?://)?(www\.)?github\.com/", "", repo, flags=re.I))
    else:  # gh may pick any remote of the clone, `upstream` before `origin`
        remotes = (git(folder, "remote", "-v") or "").splitlines()
        targets += [slug(line.split()[1]) for line in remotes] or [None]
        chosen = (git(folder, "config", "--get-regexp", r"^remote\..*\.gh-resolved$") or "").splitlines()  # gh repo set-default
        targets += [repo for repo in (line.split()[-1] for line in chosen) if repo != "base"]
    return all(gh_may_merge(target) for target in targets)


def merge_problem(words, folder, command):
    program, rest = words[0], words[1:]
    if program == "gh" or program.startswith("$"):
        bare = [w for n, w in enumerate(rest) if not w.startswith("-") and (n == 0 or rest[n - 1] not in ("-R", "--repo"))]
        if bare[:2] == ["pr", "merge"]:
            pull, repo, switches = merge_call(rest)
            if {"--help", "-h", "--disable-auto"} & switches:
                return None
            if merges_with_gh(pull, repo, folder, command):
                return "use plain gh pr merge here, without --admin or --auto." if {"--admin", "--auto"} & switches else None
            return f"gh pr merge skips the checks. {USE}"
        if bare[:1] == ["api"]:
            return rest_write("gh", rest[rest.index("api") + 1 :])
    if program == "curl":
        return rest_write("curl", rest)
    return None


def git_parts(words, cwd):
    """(folder, subcommand, arguments) of a git command."""
    n = 1
    while n < len(words) and words[n].startswith("-"):
        if words[n] == "-C" and n + 1 < len(words):
            cwd = os.path.join(cwd, os.path.expanduser(words[n + 1]))
        n += 2 if words[n] in ("-C", "-c", "--git-dir", "--work-tree") else 1
    return cwd, words[n] if n < len(words) else "", words[n + 1 :]


def switched_to(folder, action, args, left):
    """The branch a git checkout or switch goes to, or None when it only restores files. left: the one this line was on before."""
    args = [re.sub(r"^-[qflt]+(?=[bBcC])", "-", a) for a in args]  # -qb NAME is -q -b NAME
    if new := option(args, "-b", "-B", "-c", "-C", "--create", "--orphan"):
        return new
    names = [a for a in args if a == "-" or not a.startswith("-")]
    if len(names) != 1 or "--" in args:
        return None
    if names[0] == "-":
        return left or git(folder, "rev-parse", "--abbrev-ref", "@{-1}")
    if {"-t", "--track"} & set(args):
        return names[0].partition("/")[2]
    known = action == "switch" or names[0] in MAIN or any(git(folder, "rev-parse", "-q", "--verify", f"refs/{kind}/{names[0]}") for kind in ("heads", "remotes/origin"))
    return names[0] if known else None


def top_of(folder):
    return git(folder, "rev-parse", "--show-toplevel")


def push_problem(folder, args, branch):
    """branch: the one this push starts from."""
    if {"--dry-run", "-n", "--delete", "-d"} & set(args):
        return None
    takes_value = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
    names, skip = [], False
    for arg in args:
        if skip:
            skip = False
        elif arg in takes_value:
            skip = True
        elif not arg.startswith("-"):
            names.append(arg)
    remote, refs = (names[0] if names else "origin"), names[1:]
    if "--tags" in args and not refs:
        return None
    if {"--all", "--mirror", "--branches"} & set(args):
        targets = MAIN & set((git(folder, "for-each-ref", "--format=%(refname:short)", "refs/heads") or "").split())
    else:
        if not refs:
            refs = [branch]
        targets = set()
        for ref in refs:
            target = ref.lstrip("+").split(":")[-1].removeprefix("refs/heads/")
            targets.add(branch if target in ("HEAD", "@") else target)
        targets &= MAIN
    if not targets:
        return None
    url = git(folder, "remote", "get-url", "--push", remote)
    repo = slug(url or remote)
    if not is_guarded(repo) or main_is_open(repo):
        return None  # someone else's, a local path, or a repo that works on main
    known = remote if url else "origin"
    if not any(git(folder, "rev-parse", "-q", "--verify", f"refs/remotes/{known}/{name}") for name in targets):
        return None  # the first push of a new repo
    return f"this pushes straight to {', '.join(sorted(targets))}. Push a branch, open a pull request, then use merge-pr."


def commit_problem(folder):
    top = top_of(folder)
    if not top or not guarded(folder) or not any(os.path.exists(f"{top}/{name}") for name in ("lefthook.yml", ".lefthook.yml")):
        return None
    hook = Path(git(folder, "rev-parse", "--path-format=absolute", "--git-path", "hooks") or top) / "pre-commit"
    if hook.is_file() and os.access(hook, os.X_OK) and re.search(r"lefthook|\.config/scripts/", hook.read_text(errors="replace")):
        return None
    path = git(folder, "config", "core.hooksPath")
    fix = f"cd {top} && " + ("git config --unset core.hooksPath && " if path else "") + "lefthook install"
    return f"this clone's git hooks are not installed, so nothing would check the commit. Run once (all its worktrees share it): {fix}"


def names_a_merge(command):
    if re.search(r"\bgh\b[^\n]{0,200}\bpr\s+((-R|--repo)[ =]\S+\s+)?merge\b|/pulls/\S{1,30}/merge\b|\bmergePullRequest\s*\(", command):
        return f"this command could not be read, and it names a merge. {USE}"
    return None


def coarse(command):
    """The coarse look, for text that could not be judged properly."""
    return names_a_merge(command) or port_kill.named_in(command)


def problem(command, cwd):
    branches, left = {}, {}  # what this line checked out and left, per clone
    try:
        for words, cwd in steps(command, cwd, top_of):
            if words[0] == "git":
                folder, action, args = git_parts(words, cwd)
                if action in ("checkout", "switch", "push"):
                    top = top_of(folder)
                    branch = branches.get(top) or git(folder, "symbolic-ref", "--short", "HEAD") or ""
                    if action == "push":
                        if why := push_problem(folder, args, branch):
                            return why
                    elif name := switched_to(folder, action, args, left.get(top)):
                        branches[top], left[top] = name, branch
                if action == "commit" and "--help" not in args and (why := commit_problem(folder)):
                    return why
            elif why := merge_problem(words, cwd, command) or port_kill.problem(words, cwd):
                return why
    except Unreadable:
        return coarse(command)
    return None


class TooSlow(Exception):
    pass


def give_up(*_):
    raise TooSlow


def main():
    command = ""
    signal.signal(signal.SIGALRM, give_up)
    signal.setitimer(signal.ITIMER_REAL, float(os.environ.get("GUARD_GIT_TIMEOUT", "5")))
    try:
        call = json.loads(sys.stdin.buffer.read())
        if call.get("tool_name") not in ("Bash", "Monitor"):
            return 0
        command = (call.get("tool_input") or {}).get("command") or ""
        why = problem(command, call.get("cwd") or "/")
        signal.setitimer(signal.ITIMER_REAL, 0)
    except Exception as error:  # the type only: the message could quote the command, which may hold a token
        signal.setitimer(signal.ITIMER_REAL, 0)
        print(f"guard-git could not judge this command ({type(error).__name__})", file=sys.stderr)
        why = coarse(command)
    if why:
        print(f"BLOCKED by guard-git: {why}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""PreToolUse hook for Bash. Blocks (exit 2):
- every way to merge a pull request except ~/.claude/bin/merge-pr
- a push or API write straight to main or master
- `git commit` in one of the owner's repos whose lefthook hooks are not installed in the clone

Quoting these commands is fine: only commands the shell would run count. A script file that merges
is not seen; `merge-pr --audit` finds that afterwards. Owners and exceptions: ../merge-rules.json.
"""
import json
import os
import re
import sys
from pathlib import Path

from repos import RULES, git, guarded, origin
from shell_commands import Unreadable, commands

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


def rest_write(program, words):
    """Why a gh api or curl call is refused, or None."""
    text = " ".join(words)
    if program == "gh" and "graphql" in words or "/graphql" in text:
        if re.search(r"\b(mergePullRequest|enablePullRequestAutoMerge|mergeBranch|enqueuePullRequest)\b", text):
            return f"this merges through GraphQL. {USE}"
        return None
    fields = any(re.match(r"(-f|-F|-d|--field|--raw-field|--input|--data)", w) for w in words)
    method = (option(words, "-X", "--method", "--request") or ("POST" if fields else "GET")).upper()
    if method == "GET":
        return None
    if re.search(r"/pulls/[^/\s]+/merge(\s|$|\?)", text) or re.search(r"/merges(\s|$)", text):
        return f"this merges through the API. {USE}"
    if re.search(r"/git/refs/heads/(main|master)(\s|$)", text):
        return "this moves main through the API. Open a pull request."
    if "/contents/" in text and method in ("PUT", "DELETE"):
        branch = re.search(r"\bbranch=(\S+)", text)
        if not branch or branch[1] in MAIN:
            return "this commits to main through the API. Push a branch and open a pull request."
    return None


def merge_problem(words):
    program, rest = words[0], words[1:]
    if program == "gh" or program.startswith("$"):
        bare = [w for n, w in enumerate(rest) if not w.startswith("-") and (n == 0 or rest[n - 1] not in ("-R", "--repo"))]
        if bare[:2] == ["pr", "merge"] and not {"--help", "-h", "--disable-auto"} & set(rest):
            return f"gh pr merge skips the checks. {USE}"
        if bare[:1] == ["api"]:
            return rest_write("gh", rest[rest.index("api") + 1 :])
    if program == "curl" and "api.github.com" in " ".join(rest):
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


def push_problem(folder, args):
    if {"--dry-run", "-n", "--delete", "-d", "--tags"} & set(args):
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
    if {"--all", "--mirror", "--branches"} & set(args):
        targets = MAIN & set((git(folder, "for-each-ref", "--format=%(refname:short)", "refs/heads") or "").split())
    else:
        branch = git(folder, "symbolic-ref", "--short", "HEAD") or ""
        if not refs:
            refs = [branch]
        targets = set()
        for ref in refs:
            target = ref.lstrip("+").split(":")[-1].removeprefix("refs/heads/")
            targets.add(branch if target in ("HEAD", "@") else target)
        targets &= MAIN
    if not targets or not guarded(folder) or origin(folder) in RULES["push_to_main_ok"]:
        return None
    if git(folder, "remote", "get-url", remote) is None and not re.search(r"github\.com", remote):
        return None  # a local path or a test remote
    if not any(git(folder, "rev-parse", "-q", "--verify", f"refs/remotes/origin/{name}") for name in targets):
        return None  # the first push of a new repo
    return f"this pushes straight to {', '.join(sorted(targets))}. Push a branch, open a pull request, then use merge-pr."


def commit_problem(folder):
    top = git(folder, "rev-parse", "--show-toplevel")
    if not top or not guarded(folder) or not any(os.path.exists(f"{top}/{name}") for name in ("lefthook.yml", ".lefthook.yml")):
        return None
    hook = Path(git(folder, "rev-parse", "--path-format=absolute", "--git-path", "hooks") or top) / "pre-commit"
    if hook.is_file() and os.access(hook, os.X_OK) and re.search(r"lefthook|\.config/scripts/", hook.read_text(errors="replace")):
        return None
    path = git(folder, "config", "core.hooksPath")
    fix = f"cd {top} && " + ("git config --unset core.hooksPath && " if path else "") + "lefthook install"
    return f"this clone's git hooks are not installed, so nothing would check the commit. Run once (all its worktrees share it): {fix}"


def problem(command, cwd):
    try:
        found = commands(command)
    except Unreadable:
        if re.search(r"\bgh\b[^\n]*\bpr\s+merge\b|/pulls/\S+/merge\b", command):
            return f"this command could not be read, and it names a merge. {USE}"
        return None
    for words in found:
        if words[0] in ("cd", "pushd") and len(words) > 1:
            cwd = os.path.join(cwd, os.path.expanduser(words[1]))
        elif words[0] == "git":
            folder, action, args = git_parts(words, cwd)
            if action == "push" and (why := push_problem(folder, args)):
                return why
            if action == "commit" and "--help" not in args and (why := commit_problem(folder)):
                return why
        elif why := merge_problem(words):
            return why
    return None


def main():
    call = json.load(sys.stdin)
    if call.get("tool_name") not in ("Bash", "Monitor"):
        return 0
    why = problem(call.get("tool_input", {}).get("command") or "", call.get("cwd") or os.getcwd())
    if why:
        print(f"BLOCKED by guard-git: {why}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

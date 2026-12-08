#!/usr/bin/env python3
"""UserPromptSubmit: inject the docs/context/INDEX.md lines that match the prompt.

Index lines are "trigger -> doc". Score each line by how many distinct
prompt keywords it contains; print the top few as context. Prints nothing
when nothing matches, so short prompts ("check in") cost zero tokens.
"""
import json, os, re, sys

MAX_LINES = 3
MIN_SCORE = 2          # distinct keyword hits a line needs
STOP = set("""about above after again also always another anything around because
before being below between could does doing done each even every first from have
having here into just like look looks make maybe more most much need needs only other
over really right same seems should since some something still such sure than that
their them then there these they thing things think this those through want were what
when where which while will with would your yeah okay going doesnt dont cant wont
lets thats whats theres engram please thanks""".split())


def index_files(cwd):
    """(repo_name, text) for cwd and its direct subdirs. Prefers origin/main's
    INDEX.md, so a checkout on an old branch still gets the current index."""
    import subprocess
    seen, out = set(), []
    roots = [cwd]
    try:
        roots += [os.path.join(cwd, d) for d in os.listdir(cwd)]
    except OSError:
        pass
    for r in roots:
        real = os.path.realpath(r)
        if real in seen or not os.path.isdir(real):
            continue
        seen.add(real)
        text = ""
        if os.path.exists(os.path.join(real, ".git")):
            res = subprocess.run(["git", "-C", real, "show", "origin/main:docs/context/INDEX.md"],
                                 capture_output=True, text=True, timeout=2)
            text = res.stdout if res.returncode == 0 else ""
        p = os.path.join(real, "docs", "context", "INDEX.md")
        if not text and os.path.isfile(p):
            text = open(p, encoding="utf-8", errors="ignore").read()
        if text:
            out.append((os.path.basename(real), text))
    return out


def keywords(text):
    words = re.findall(r"[a-z][a-z0-9_\-]{3,}", text.lower())
    return {w.strip("-_") for w in words if w not in STOP}


def main():
    data = json.load(sys.stdin)
    prompt = data.get("prompt") or ""
    cwd = data.get("cwd") or os.getcwd()
    # The repo ships its own copy (engram-workspace); don't inject twice.
    if os.path.realpath(os.path.dirname(__file__)) != os.path.realpath(os.path.join(cwd, ".claude", "hooks")) \
            and os.path.isfile(os.path.join(cwd, ".claude", "hooks", "context-index-router.py")):
        return
    kws = keywords(prompt)
    if len(kws) < 2:
        return
    scored = []
    for repo, text in index_files(cwd):
        for line in text.splitlines():
            if not line.startswith("- ") or "→" not in line:
                continue
            low = line.lower()
            score = sum(1 for k in kws if k in low)
            if score >= MIN_SCORE:
                scored.append((score, repo, line.strip()[2:]))
    if not scored:
        return
    here = os.path.basename(os.path.realpath(cwd))
    # best score first; on ties prefer the index of the repo we are in
    scored.sort(key=lambda x: (-x[0], x[1] != here))
    seen, picked = set(), []
    for _, repo, line in scored:
        # dedupe by target doc basename (same doc is indexed from several repos)
        target = line.rsplit("→", 1)[-1].strip().strip("`").split("/")[-1].split()[0].strip("`.,;")
        if target in seen:
            continue
        seen.add(target)
        picked.append((repo, line))
        if len(picked) == MAX_LINES:
            break
    print("Context docs that may apply (matched from docs/context/INDEX.md; read the doc before working in this area):")
    for repo, line in picked:
        print(f"- [{repo}] {line[:300]}")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # ponytail: never block a prompt on a routing failure

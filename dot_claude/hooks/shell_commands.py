"""Splits a bash command line into the commands it would run, so a hook can judge commands, not text.

commands('cd x && git commit -m "gh pr merge 1"') gives [['cd','x'], ['git','commit','-m','gh pr merge 1']].
Quoted text, comments and here-documents are never commands, unless a shell is told to run them
(`bash -c`, `eval`, `bash <<EOF`, `$(...)`, backticks). A script file is not opened.
['('] and [')'] mark a subshell, whose `cd` ends with it; ['=', 'A=b'] is an assignment on its own.
"""
import os
import re

SHELLS = {"bash", "sh", "zsh", "dash"}
RUNNERS = {"op", "mise", "direnv", "uv"}  # these run what follows `--`
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "}", "time", "fi", "done", "coproc"}
# wrapper: options that take a value
WRAPPERS = {
    "timeout": {"-k", "-s", "--signal", "--kill-after"}, "nohup": set(), "nice": {"-n"}, "command": set(), "builtin": set(),
    "exec": {"-a"}, "stdbuf": {"-i", "-o", "-e"}, "sudo": {"-u", "-g"}, "env": {"-u", "-C", "-S"}, "setsid": set(),
    "ionice": {"-c", "-n"}, "xargs": {"-I", "-n", "-P", "-d", "-L", "-s", "-a", "-E"}, "watch": {"-n"}, "flock": {"-w", "-E"},
    "systemd-run": {"-p", "-u", "--unit", "--property"}, "chronic": set(), "rtk": set(),
}
ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*\+?=")


class Unreadable(Exception):
    """Quotes or brackets do not close: bash would not run it either, or this reader is wrong."""


HEREDOC = re.compile(r"<<(-?)\s*(['\"]?)(?!\d)([\w.-]+)\2")  # 1 << 2 is a sum
ANSI = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.S)  # $'it\'s'
LETTERS = re.compile(r"[^\s\\'\"$`<>&;|()]+")


def _heredoc_text(text, i, mark, dash):
    """The body of a here-document that starts at line start i: (body, index after its end mark)."""
    lines = []
    while i < len(text):
        end = text.find("\n", i)
        end = len(text) if end < 0 else end
        line, i = text[i:end], end + 1
        if (line.lstrip("\t") if dash else line) == mark:
            break
        lines.append(line)
    return "\n".join(lines), i


def _until_paren(text, i):
    """Index of the `)` that closes the `(` before i."""
    depth, waiting = 1, []
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 1
        elif match := ANSI.match(text, i):
            i = match.end() - 1
        elif c == "#" and text[i - 1] in " \t\n;(":
            i = text.find("\n", i) - 1
            if i < 0:
                raise Unreadable
        elif c == "'":
            i = text.find("'", i + 1)
            if i < 0:
                raise Unreadable
        elif c == '"':
            i = _double(text, i + 1, [])[1] - 1
        elif text.startswith("<<<", i):
            i += 2
        elif match := HEREDOC.match(text, i):
            waiting.append((match[3], bool(match[1])))
            i = match.end() - 1
        elif c == "\n" and waiting:
            i += 1
            for mark, dash in waiting:
                _, i = _heredoc_text(text, i, mark, dash)
            waiting = []
            i -= 1
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if not depth:
                return i
        i += 1
    raise Unreadable


def _dollar(text, i, nested):
    """Text at `$`: returns (what it reads as, next index) and collects command substitutions."""
    if text.startswith("$((", i):
        end = _until_paren(text, i + 2)
        return text[i : end + 1], end + 1
    if text.startswith("$(", i):
        end = _until_paren(text, i + 2)
        nested.append(text[i + 2 : end])
        return text[i : end + 1], end + 1
    if text.startswith("${", i):
        end = text.find("}", i)
        if end < 0:
            raise Unreadable
        return text[i : end + 1], end + 1
    return "$", i + 1


def _double(text, i, nested):
    """The inside of a double-quoted string that starts at i: (value, index after the quote)."""
    out = []
    while i < len(text):
        c = text[i]
        if c == '"':
            return "".join(out), i + 1
        if c == "\\" and i + 1 < len(text):
            out.append(text[i + 1] if text[i + 1] in '"\\$`\n' else text[i : i + 2])
            i += 2
        elif c == "$":
            value, i = _dollar(text, i, nested)
            out.append(value)
        elif c == "`":
            end = text.find("`", i + 1)
            if end < 0:
                raise Unreadable
            nested.append(text[i + 1 : end])
            out.append(text[i : end + 1])
            i = end + 1
        else:
            out.append(c)
            i += 1
    raise Unreadable


def _split(text):
    """[(words, here-document text)], and the nested command strings."""
    found, nested, words, word, heredocs = [], [], [], None, []
    body = {"text": ""}
    i = 0

    def end_word():
        nonlocal word
        if word is not None:
            words.append(word)
            word = None

    def end_command():
        nonlocal words, body
        end_word()
        if words or body["text"]:
            found.append((words, body))
        words, body = [], {"text": ""}

    while i < len(text):
        c = text[i]
        if c == "\\":
            if text[i + 1 : i + 2] != "\n":
                word = (word or "") + text[i + 1 : i + 2]
            i += 2
        elif c == "'":
            end = text.find("'", i + 1)
            if end < 0:
                raise Unreadable
            word = (word or "") + text[i + 1 : end]
            i = end + 1
        elif c == '"':
            value, i = _double(text, i + 1, nested)
            word = (word or "") + value
        elif match := ANSI.match(text, i):
            word = (word or "") + re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m[1], m[1]), match[1], flags=re.S)
            i = match.end()
        elif c == "$":
            value, i = _dollar(text, i, nested)
            word = (word or "") + value
        elif c == "`":
            end = text.find("`", i + 1)
            if end < 0:
                raise Unreadable
            nested.append(text[i + 1 : end])
            word = (word or "") + text[i : end + 1]
            i = end + 1
        elif c == "#" and word is None:
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
        elif text.startswith("<<", i) and not text.startswith("<<<", i):
            end_word()
            if match := HEREDOC.match(text, i):
                heredocs.append((match[3], bool(match[1]), body))
                i = match.end()
            else:
                i += 2
        elif text.startswith("<<<", i):
            end_word()
            i += 3
        elif c in "<>" or (c == "&" and text[i + 1 : i + 2] == ">"):
            if word is not None and word.isdigit():
                word = None
            end_word()
            if text[i + 1 : i + 2] == "(":
                end = _until_paren(text, i + 2)
                nested.append(text[i + 2 : end])
                i = end + 1
                continue
            match = re.compile(r"&?[<>]+[&|]?\s*(\d+-?|-)?").match(text, i)
            i = match.end()
            if not match[1]:
                words.append(">")  # the next word is a file name
        elif c == "\n":
            end_command()
            i += 1
            for mark, dash, target in heredocs:
                found_text, i = _heredoc_text(text, i, mark, dash)
                target["text"] += found_text
            heredocs = []
        elif c in ";|&()":
            end_command()
            if c in "()":
                found.append(([c], {"text": ""}))
            i += 1
        elif c.isspace():
            end_word()
            i += 1
        else:
            run = LETTERS.match(text, i)[0]
            word = (word or "") + run
            i += len(run)
    end_command()
    return found, nested


def _plain(words):
    """Without redirections, keywords, assignments and wrappers: the program and its arguments."""
    kept, skip = [], False
    for word in words:
        if skip:
            skip = False
        elif word == ">":
            skip = True
        else:
            kept.append(word)
    while kept:
        first = kept[0].rsplit("/", 1)[-1]
        if first == "command" and kept[1:2] in (["-v"], ["-V"]):
            return []  # asks whether a program is there, runs none
        if first == "function":
            kept = kept[2:]
        elif first in RUNNERS and "--" in kept:
            kept = kept[kept.index("--") + 1 :]
        elif first in KEYWORDS or ASSIGNMENT.match(kept[0]):
            kept = kept[1:]
        elif first in WRAPPERS:
            takes, kept = WRAPPERS[first], kept[1:]
            while kept and (kept[0].startswith("-") or ASSIGNMENT.match(kept[0])):
                kept = kept[2:] if kept[0] in takes else kept[1:]
            if first in ("timeout", "flock") and kept:
                kept = kept[1:]  # the duration, the lock file
        else:
            return [first] + kept[1:]
    return []


def _inside(text, depth):
    return [["("], *commands(text, depth + 1), [")"]]


def commands(text, depth=0):
    if depth > 6:
        raise Unreadable
    found, nested = _split(text)
    result = []
    for words, body in found:
        plain = _plain(words)
        if plain:
            result.append(plain)
        elif words and all(ASSIGNMENT.match(word) for word in words):
            result += [["=", word] for word in words]
        if plain and plain[0] in SHELLS:
            for n, word in enumerate(plain[1:], 1):
                if re.fullmatch(r"-[a-z]*c[a-z]*", word) and n + 1 < len(plain):
                    result += _inside(plain[n + 1], depth)
                    break
            else:
                if body["text"]:
                    result += _inside(body["text"], depth)
        elif plain and plain[0] == "eval":
            result += commands(" ".join(plain[1:]), depth + 1)
    for inner in nested:
        result += _inside(inner, depth)
    return result


def filled(word, variables):
    """`~` and variables with a value known here; the others stay, and no folder has such a name."""
    return re.sub(r"\$(?:\{(\w+)\}|(\w+))", lambda m: variables.get(m[1] or m[2], m[0]), os.path.expanduser(word))


def steps(command, cwd, top_of=None):
    """(words, folder) of each command, with `cd` and the variables set on the line worked out.

    top_of(folder) answers `cd "$(git rev-parse --show-toplevel)"`."""
    variables, outside = dict(os.environ), []
    for words in commands(command):
        if words[0] == "(":
            outside.append((cwd, dict(variables)))
        elif words[0] == ")":
            cwd, variables = outside.pop() if outside else (cwd, variables)
        elif words[0] in ("=", "export", "declare", "local", "readonly"):
            for name, equals, value in (word.partition("=") for word in words[1:]):
                if equals:
                    variables[name] = filled(value, variables)
        elif words[0] in ("for", "read"):  # the value is not known here, whatever the environment says
            for name in words[1:2] if words[0] == "for" else words[1:]:
                variables.pop(name, None)
        else:
            words = [filled(word, variables) for word in words]
            words[0] = os.path.basename(words[0]) or words[0]
            if words[0] in ("cd", "pushd") and len(words) > 1:
                here = top_of and words[1] == "$(git rev-parse --show-toplevel)"
                cwd = (top_of(cwd) if here else None) or os.path.join(cwd, words[1])
            else:
                yield words, cwd

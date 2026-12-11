"""agentread guard: keep coding agents from leaking secrets and from flooding their context.

Pure functions, no agent framework inside. Adapters (Claude Code hook, Hermes plugin) call
`check_command()` and turn the verdict into their tool's block format.

Two rules:
  1. SECRET GUARD (always on, whole disk, cannot be bypassed): a command that would print the
     contents of a secret file (.env, *.pem, id_rsa, ...) is refused. Count-only forms, key-name
     listings and `agentread keys` are allowed.
  2. BROAD-SEARCH GUARD (opt-in): inside folders named in AGENTREAD_GUARD_DIRS, unbounded raw
     grep/find/cat/tree is refused and the agent is shown the equivalent agentread command.
     Folders in AGENTREAD_GUARD_EXEMPT (for example real code repos) are never blocked.
     AGENTREAD_BYPASS=1 in front of a command skips rule 2 only.

Fails open: any internal error allows the command. A guard must never wedge the agent.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import time
from typing import List, Optional, Tuple

SEARCH = {"rg", "grep", "egrep", "fgrep", "ag", "ack", "find", "fd", "fdfind", "locate", "mdfind", "tree"}
DUMP = {"cat", "bat", "less", "more", "strings"}
BOUNDED = {"head", "tail"}
GREP_FAMILY = {"grep", "egrep", "fgrep", "rg", "ag", "ack"}
SINKS = {"wc", "head", "tail", "sort", "uniq", "cut", "tr", "comm", "awk", "sed"}
PREFIXES = {"sudo", "time", "command", "nice", "nohup", "exec", "builtin"}
PATHISH = re.compile(r"^(~|\.{1,2}/|/|\$HOME|\$\{HOME\})")
MAX_LINES = 200
MAX_DUMP = 65536      # one small file is fine to cat; bigger reads are refused


def _dirs(var: str) -> List[str]:
    return [os.path.realpath(os.path.expanduser(d)) for d in os.environ.get(var, "").split(os.pathsep) if d.strip()]


def _under(path: str, d: str) -> bool:
    return path == d or path.startswith(d + os.sep)


def _suggest(command: str) -> str:
    """Turn the blocked command into one ready-to-run agentread line the agent can copy."""
    try:
        tool = _offending_tool(command)
        stage = next((x for x in re.split(r"&&|;|\|\|", command) if re.search(rf"(^|\s){tool}(\s|$)", x)), command)
        toks = [t.strip("'\"") for t in re.split(r"\s+", stage)]
        pat = next((t for t in toks[1:] if not t.startswith("-") and not PATHISH.match(t) and t != "|"), "")
        path = next((t for t in toks[1:] if PATHISH.match(t)), "")
        path = re.sub(r"[*?\[].*$", "", path).rstrip("/") or "."
        flags = " ".join(f for f in toks[1:] if f in ("-i", "-w", "-F")) if tool == "grep" else ""
        if tool in ("cat", "less", "bat"):
            return f"  agentread read {path if path != '.' else 'FILE'} 1-80"
        if tool in ("find", "fd"):
            name = re.sub(r"^\*", "", pat) or "TEXT"
            return f"  agentread name {name} {path}"
        if tool in ("rg", "grep", "ag"):
            return f"  agentread {flags + ' ' if flags else ''}grep '{pat or 'REGEX'}' {path}"
    except Exception:
        pass
    return "  agentread grep 'REGEX' DIR"


HINT = (
    "agentread guard: blocked a broad raw `{tool}` in a guarded folder. It floods the context with tokens.\n"
    "Run this instead (ready to copy):\n"
    "{suggestion}\n"
    "Other shapes: agentread name TEXT | map DIR | outline FILE | recent DIR | read FILE A-B.\n"
    "Counting or peeking needs no change: end the pipeline in `wc -l` / `head`, or use grep -c / -l.\n"
    "Need the raw, unfiltered output? Prefix the command with AGENTREAD_BYPASS=1, or use `agentread raw`."
)


def log(verdict: str, tool: str, cmd: str, workdir: str = "", session_id: str = "") -> None:
    """Append one JSON line to $AGENTREAD_GUARD_LOG. Off unless that variable is set.
    The command is secret-redacted and cut to 400 chars before it touches disk."""
    path = os.environ.get("AGENTREAD_GUARD_LOG")
    if not path:
        return
    try:
        from .cli import redact
        path = os.path.expanduser(path)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > 1_000_000:
            os.replace(path, path + ".1")
        c = redact(cmd)
        c = c if len(c) <= 400 else c[:400] + f"...[{len(cmd)} chars]"
        with open(path, "a") as fh:
            fh.write(json.dumps({"ts": int(time.time()), "verdict": verdict, "tool": tool, "cmd": c,
                                 "workdir": workdir, "session_id": session_id}) + "\n")
    except Exception:
        pass


def _words(stage: str) -> List[str]:
    try:
        return shlex.split(stage, comments=True)
    except ValueError:
        return stage.split()


def _pipe_honouring_quotes(command: str) -> List[str]:
    """Split on unquoted | only, so a pipe inside a quoted regex is not treated as a stage."""
    parts, buf, quote = [], [], None
    for ch in command:
        if quote:
            if ch == quote:
                quote = None
            buf.append(ch)
        elif ch in "'\"":
            quote = ch
            buf.append(ch)
        elif ch == "|":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts


def _stages(command: str) -> List[List[str]]:
    out: List[List[str]] = []
    for statement in re.split(r"\n|;|&&|\|\|", command):
        for stage in _pipe_honouring_quotes(statement):
            if stage.strip():
                out.append(_words(stage))
    return out


def _unbounded_head_tail(words: List[str]) -> bool:
    for i, w in enumerate(words):
        n: Optional[int] = None
        m = re.fullmatch(r"-n(\d+)", w) or re.fullmatch(r"-(\d+)", w)
        if m:
            n = int(m.group(1))
        elif w in ("-n", "--lines") and i + 1 < len(words) and words[i + 1].isdigit():
            n = int(words[i + 1])
        elif w.startswith("--lines=") and w[8:].isdigit():
            n = int(w[8:])
        if n is not None:
            return n > MAX_LINES
    return True          # head/tail with no count == whole file


def _bounded_output(command: str) -> bool:
    """True when the pipeline cannot dump much: it ends in a sink or only counts/names matches."""
    stages = _stages(command)
    if len(stages) > 1:
        for stage in reversed(stages[1:]):
            if stage and os.path.basename(stage[0]) in SINKS:
                return True
            break
    for words in stages:
        if any(w in ("-c", "-l", "--count", "--files-with-matches", "--files-only") for w in words):
            return True
        # clustered short flags (-rc, -rnl) mean the same as separate ones, for the grep family only
        if any(os.path.basename(w) in GREP_FAMILY for w in words[:3]) and any(
                re.fullmatch(r"-[A-Za-z]*[cl][A-Za-z]*", w) for w in words[1:]):
            return True
    return False


def _path_refs(command: str, workdir: str) -> List[str]:
    """Resolved paths named in the command.

    Tokens that carry shell/regex punctuation (a pattern echoed in a quoted regex) are not
    paths; a glob is treated as the directory it starts in. This keeps the guard from firing
    on text that merely contains "the project root" inside a search pattern.
    """
    refs = []
    for words in _stages(command):
        for w in words:
            if not PATHISH.match(w) or w in ("/", "~"):
                continue
            if any(ch in w for ch in "|()&;'\"\\`$<>"):
                continue
            w = re.split(r"[*?\[{]", w)[0]
            if len(w) < 2:
                continue
            p = os.path.expanduser(w)
            if not os.path.isabs(p):
                p = os.path.join(workdir or os.getcwd(), p)
            refs.append(os.path.normpath(p))
    return refs


def _classify(path: str) -> str:
    """'outside' | 'repo' | 'broad' for one resolved path (lexical).
    A path under AGENTREAD_GUARD_EXEMPT is never guarded, even inside a guarded folder."""
    if any(_under(path, d) for d in _dirs("AGENTREAD_GUARD_EXEMPT")):
        return "repo"
    if any(_under(path, d) for d in _dirs("AGENTREAD_GUARD_DIRS")):
        return "broad"
    return "outside"


def _zone(command: str, workdir: str) -> str:
    """Worst zone the command touches: broad > repo > outside."""
    zones = {_classify(p) for p in _path_refs(command, workdir)}
    if workdir:
        zones.add(_classify(os.path.realpath(os.path.expanduser(workdir))))
    if "broad" in zones:
        return "broad"
    if "repo" in zones:
        return "repo"
    return "outside"


def _dump_is_small(words: List[str]) -> bool:
    """True when `cat`-style read names only existing regular files whose total size is small.

    A single small file is cheap to read, so the guard should not force a tool change for it;
    directories, missing paths, globs and big files are still blocked.
    """
    args = [w for w in words[1:] if not w.startswith("-")]
    if not args:
        return False
    total = 0
    for a in args:
        if any(ch in a for ch in "*?[{"):
            return False
        p = os.path.expanduser(a)
        if not os.path.isfile(p):
            return False
        total += os.path.getsize(p)
        if total > MAX_DUMP:
            return False
    return True


def _uses_agentread(command: str) -> bool:
    """True when any stage of the command invokes agentread itself (adoption log, not a block)."""
    for words in _stages(command):
        while words and (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]) or words[0] in PREFIXES):
            words = words[1:]
        if words and os.path.basename(words[0]) in ("agentread", "aread"):
            return True
    return False


SECRET_NAMES = [".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*",
                ".npmrc", ".netrc", "auth.json", "token.json", "*credentials*.json",
                "service-account*.json", "*.keystore", ".pgpass", ".git-credentials"]   # kept equal to cli.SECRET_NAMES (tested)
SECRET_ALLOW = ["*.example", "*.sample", "*.template"]
SECRET_READERS = {"rg", "grep", "egrep", "fgrep", "ag", "ack", "cat", "bat", "less", "more", "strings",
                  "head", "tail", "sed", "awk", "cut"}
COUNT_ONLY = {"-c", "--count", "-l", "-L", "-q", "--quiet", "--silent", "--files-with-matches",
              "--files-without-match"}
SECRET_HINT = (
    "agentread guard: blocked a value-revealing read of a secret file ({file}).\n"
    "Whatever a command prints is sent to the model provider and stored in the transcript.\n"
    "To check whether a key is set, run (ready to copy):\n"
    "  agentread keys {file} NAME      -> exit 0 if set, 1 if empty or missing, never prints the value\n"
    "  agentread keys {file}           -> every key name with set|empty\n"
    "Count-only forms (grep -c / -l / -q, ... | wc -l) are allowed."
)


def _is_secret_name(token: str) -> bool:
    b = os.path.basename(token.rstrip("/"))
    if not b or any(fnmatch.fnmatch(b, p) for p in SECRET_ALLOW):
        return False
    return any(fnmatch.fnmatch(b, p) for p in SECRET_NAMES)


def _names_only_pattern(pat: str) -> bool:
    """True when `grep -o PAT` on a KEY=value file can only print key names, never a value.
    Anchored at line start with name characters (stops at '='), or a literal word of 3+ chars.
    Any '=', '.', escape, lookaround, brace or negated class (the ways to reach a value) is refused."""
    if not pat or re.search(r"[=.\\$(){}?<>!]|\[\^", pat):
        return False
    if re.fullmatch(r"\^[A-Za-z0-9_\[\]\-*+|]*", pat):
        return True
    return bool(re.fullmatch(r"[A-Za-z0-9_|\[\]\-*+]+", pat)) and bool(re.search(r"[A-Za-z0-9_]{3,}", pat))


def _secret_read(command: str, workdir: str) -> Optional[str]:
    """Return the secret file a reader would print values from, anywhere on disk; None if fine.
    Count-only flags and a trailing `| wc` are fine: they reveal presence, never values."""
    if re.search(r"\|\s*wc\b", command):
        return None
    for statement in re.split(r"\n|;|&&|\|\|", command):
        for stage in [s for s in _pipe_honouring_quotes(statement) if s.strip()]:
            words = _words(stage)
            while words and (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]) or words[0] in PREFIXES):
                words = words[1:]
            if not words:
                continue
            tool = os.path.basename(words[0])
            if tool not in SECRET_READERS:
                break
            args = words[1:]
            if any(a in COUNT_ONLY or (re.fullmatch(r"-[A-Za-z]*[clLq][A-Za-z]*", a) and tool in
                                       {"grep", "egrep", "fgrep", "rg", "ag", "ack"}) for a in args):
                break
            positional = [a for a in args if not a.startswith("-")]
            has_explicit_pattern = any(a in ("-e", "-f", "--regexp") or a.startswith("--regexp=") for a in args)
            if (tool in {"grep", "egrep", "fgrep", "rg", "ag", "ack"} and not has_explicit_pattern and positional
                    and any(re.fullmatch(r"-[A-Za-z]*o[A-Za-z]*", a) for a in args)
                    and _names_only_pattern(positional[0])):
                break                                # -o prints only the match; this pattern cannot reach a value
            if tool in {"grep", "egrep", "fgrep", "rg", "ag", "ack", "sed", "awk"} and not has_explicit_pattern:
                positional = positional[1:]          # first positional is the pattern / script, not a file
            for tok in positional:
                if not _is_secret_name(tok):
                    continue
                expanded = os.path.expanduser(tok)
                pathlike = "/" in tok or tok.startswith("~") or os.path.isfile(
                    os.path.join(workdir or os.getcwd(), expanded))
                if pathlike:
                    return tok
            break
    return None


def _offending_tool(command: str) -> Optional[str]:
    """The reading/search tool that starts a pipeline. Sinks and env commands before it are skipped."""
    for statement in re.split(r"\n|;|&&|\|\|", command):
        stages = [s for s in _pipe_honouring_quotes(statement) if s.strip()]
        for stage in stages:
            words = _words(stage)
            while words and (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0]) or words[0] in PREFIXES):
                words = words[1:]
            if not words:
                continue
            tool = os.path.basename(words[0])
            if tool in ("cd", "pushd", "popd", "export", "source", ".", "set", "unset", "alias"):
                continue                     # changes the environment, reads nothing
            if tool in SEARCH:
                return tool
            if tool in DUMP and not _dump_is_small(words):
                return tool
            if tool in BOUNDED and _unbounded_head_tail(words):
                return tool
            break                            # first real stage is not a reader: this pipeline is fine
    return None


def secret_file_in_path(path: str) -> bool:
    """For tools that name a file directly (an editor's Read tool): is it a secret file?"""
    return _is_secret_name(path)


def check_command(command: str, workdir: str = "", session_id: str = "") -> Tuple[str, Optional[str]]:
    """Decide one shell command. Returns (verdict, message).

    message is None when the command may run. verdict is one of
    'allow' | 'agentread' (command already uses it) | 'bypass' | 'secret_block' | 'block'.
    Never raises: on an internal error the command is allowed."""
    try:
        if not command.strip():
            return "allow", None
        if _uses_agentread(command):
            log("agentread", "agentread", command, workdir, session_id)
            return "agentread", None
        secret = _secret_read(command, workdir)           # whole disk; the bypass does not unlock it
        if secret:
            log("secret_block", "", command, workdir, session_id)
            return "secret_block", SECRET_HINT.format(file=secret)
        if "AGENTREAD_BYPASS=1" in command:
            log("bypass", "", command, workdir, session_id)
            return "bypass", None
        if re.search(r">>?\s*\S+", command) and not re.search(r">>?\s*\S+\s*\|", command):
            return "allow", None                          # redirection target: a write, not a read
        if _zone(command, workdir) != "broad" or _bounded_output(command):
            return "allow", None
        tool = _offending_tool(command)
        if not tool:
            return "allow", None
        log("block", tool, command, workdir, session_id)
        return "block", HINT.format(tool=tool, suggestion=_suggest(command))
    except Exception:
        return "allow", None

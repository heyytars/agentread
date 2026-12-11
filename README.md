# agentread

**Stop your coding agent from burning tokens on search, and from reading your secrets.**

One `grep -rn` in a real repo can dump hundreds of thousands of characters into your agent's context. That text is billed on every later turn of the session, and it pushes the useful parts out. `agentread` is a small command your agent runs instead. It returns the 15 files that matter, ranked, in under 8 KB, and it never prints a secret.

```
$ agentread grep QuerySet
docs/ref/models/querysets.txt  (203 hits)
  2: ``QuerySet`` API reference
  7: This document describes the details of the ``QuerySet`` API. It builds on the
docs/ref/contrib/gis/geoquerysets.txt  (4 hits)
  2: GIS QuerySet API Reference
  948: Returns the extent of all ``geo_field`` in the ``QuerySet`` as a 4-tuple,
tests/async/test_async_queryset.py  (5 hits)
  ...
... +323 more files (total 330): docs/releases/1.6.txt, docs/topics/db/managers.txt, docs/topics/db/exam ...
```

## The numbers

Measured on a public repo (Django, 7,109 tracked files). Re-run them yourself: `scripts/bench.py`.

| 7 typical queries | Characters returned |
|---|---|
| `grep -rn` | 4,501,571 |
| `rg -n` | 4,405,763 |
| `agentread grep` | **8,599** |

Agent tools truncate shell output, so the fair comparison is against a capped result. If your tool cuts output at 30,000 characters (an assumption, change it with `BENCH_CAP`), `agentread` still returns **95% fewer characters**, about 5,800 tokens saved per query (tokens are estimated as characters / 3.8).

**What this does not do for you.** It is not faster than `rg`: about 0.24 s per call against 0.10 s, because Python starts up. And most searches are small. In the author's own agent logs (202 real calls), the median call saved only 174 tokens. The savings come from the 1 in 4 searches that would have returned more than 2,000 tokens, and those few calls were 91% of the total. On those logs the overall cut was 93%. `agentread` doesn't help every search. It stops the one that wrecks a session.

## It does not miss files

A search tool that saves tokens by dropping results is worse than none. So the repo ships a checker that does not use ripgrep or `agentread` as its oracle:

```
git clone --depth 1 https://github.com/django/django.git /tmp/django
python scripts/verify_recall.py /tmp/django
```

It samples 120 identifiers (rare, mid and common) and compares the results with a plain Python scan of the same files. On Django: **120 of 120** match on all three checks.

| Check | Result |
|---|---|
| `agentread raw -rlF TOKEN .` returns exactly the files `grep -r` would | 120 / 120 |
| `agentread grep TOKEN` never names a file that doesn't contain it | 120 / 120 |
| The total it reports equals the true number of matching files | 120 / 120 |

## Install

Needs Python 3.9+ and [ripgrep](https://github.com/BurntSushi/ripgrep#installation).

```
pipx install git+https://github.com/heyytars/agentread
agentread doctor
```

PDF search needs `pdftotext` (poppler). DOCX and ODT work with no extra tools.

## Use

```
agentread grep REGEX [DIR]     ranked hits, best files first, at most 2 lines per file
agentread name TEXT [DIR]      files whose name contains TEXT, newest first
agentread read FILE [A-B]      a line range (default 1-80, at most 200 lines per call)
agentread outline FILE         headings and definitions with line numbers
agentread map [DIR]            folders and files with a one-line gist
agentread recent [DIR] [days]  files changed in the last N days
agentread raw [grep flags]     grep-compatible mode: same flags, same exit codes, no cap
agentread keys FILE [NAME]     key names of a .env file: set or empty, never values
agentread doctor               self-check
```

Output is capped at 8,000 bytes per call. Every capped result says how much was cut, so the agent knows what it did not see. The short alias is `aread`.

Tell your agent about it once, in `CLAUDE.md` or `AGENTS.md`:

```
Search the repo with `agentread grep REGEX DIR`, read files with `agentread read FILE A-B`.
Use `agentread raw` only when you need the full, unfiltered grep output.
To check whether a key in a .env file is set, use `agentread keys FILE NAME`.
```

## Keep secrets out of the transcript

Whatever a command prints is sent to your model provider and stored in the session log. Agents read `.env` files more often than you would expect. `agentread` has two protections.

**In the tool.** Files named `.env`, `*.pem`, `*.key`, `id_rsa*`, `.npmrc` and similar are never listed, searched or printed. Secret-shaped strings in other files (API keys, tokens, private key headers) are replaced with `[REDACTED]`.

**As a hook.** A guard stops commands that would print a secret file, before they run.

Claude Code, in `.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      { "matcher": "Bash|Read",
        "hooks": [{ "type": "command", "command": "agentread-claude-hook" }] }
    ]
  }
}
```

Hermes Agent: copy `integrations/hermes/` into your plugins folder as `agentread-guard`.

What the guard does:

| Command | Result |
|---|---|
| `cat .env`, `grep KEY .env`, `Read .env` | blocked, with the exact `agentread keys` command to use |
| `grep -c KEY .env`, `grep -l KEY .env`, `cat .env \| wc -l` | allowed (counts reveal presence, not values) |
| `grep -o '^[A-Z_]*' .env` | allowed (prints key names only) |
| `grep -o 'KEY=.*' .env` | blocked (can reach a value) |
| `cat .env.example` | allowed |

The secret rule is always on and cannot be bypassed. A second rule is opt-in: set `AGENTREAD_GUARD_DIRS` to folders where unbounded `grep -r`, `find` and `cat` should be blocked and replaced by the matching `agentread` command. Real code repos can be exempted with `AGENTREAD_GUARD_EXEMPT`. Prefix a command with `AGENTREAD_BYPASS=1` to skip this second rule once.

The guard is defense in depth, not a sandbox. See the limits below.

## What it searches

Smart mode (`grep`, `name`, `map`, ...) skips hidden folders, anything in `.gitignore`, `node_modules`, `dist`, `build`, lockfiles, minified files, binaries and files over 2 MB. Add your own rules in `<root>/.ignore`. Set `AGENTREAD_NO_DEFAULT_IGNORE=1` to turn off the built-in list. The root is the git root above your current folder, or `AGENTREAD_ROOT`. Lowercase patterns match case-insensitively (smart case), like ripgrep's `-S`.

`raw` mode behaves like `grep -r`: nothing is skipped except secret files.

## Limits

- It searches text and regexes. It is not semantic search and has no index.
- Slower than plain `rg` on a single call (Python startup, about 0.15 s).
- The guard checks the commands an agent types. It cannot see inside `bash -c "..."`, a script the agent writes and runs, or `python -c`. The `Grep` and `Glob` tools of Claude Code are not covered. Treat it as a seatbelt.
- `raw` mirrors the grep installed on your machine (GNU or BSD, they differ in small ways such as when a file name is printed). 17 flag combinations are compared against the host grep on every CI run, on both Linux and macOS. Flags outside those 17 are translated to ripgrep but not covered by a parity test. If you find a difference, open an issue.
- `grep -rc` is allowed but prints one line per file, which can be long in a big tree.
- `.doc`, `.rtf` and `.pages` need macOS. Windows is untested.
- Token figures use characters / 3.8, not a real tokenizer.

## Development

```
pip install -e ".[test]"
pytest
python scripts/leak_scan.py      # nothing personal or secret-shaped may be committed
```

Tests use synthetic fixtures only. CI runs on Linux and macOS, Python 3.9, 3.11 and 3.12.

## License

MIT

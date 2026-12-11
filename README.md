<h1 align="center">agentread</h1>

<p align="center"><b>Search for coding agents that doesn't burn your tokens or read your secrets.</b></p>

<p align="center">
  <a href="https://github.com/heyytars/agentread/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/heyytars/agentread/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-3ddc84?labelColor=101412">
  <img alt="MIT" src="https://img.shields.io/badge/license-MIT-3ddc84?labelColor=101412">
  <img alt="Linux and macOS" src="https://img.shields.io/badge/linux%20%7C%20macOS-tested-3ddc84?labelColor=101412">
</p>

<p align="center">
  <img src="docs/assets/hero.gif" width="880" alt="Animated side by side: grep sends 3,821,379 characters, agentread sends 1,285 for the same search on the Django repo">
</p>

<p align="center"><sub>A real search on the Django repo, replayed from recorded runs. Sizes and times are measured.</sub></p>

One `grep -rn` in a real repo can put hundreds of thousands of characters into your agent's context. You pay for them on every later turn, and they push the useful parts out. `agentread` returns the 15 files that matter, ranked, in under 8 KB. It also keeps `.env` values out of the transcript.

<p align="center">
  <img src="docs/assets/stats.png" width="880" alt="95% fewer characters than grep, 120 of 120 searches matched an independent oracle, 0.24 seconds per search">
</p>

## See it yourself

| | |
|---|---|
| **In your terminal, on your code** | `agentread demo "TODO"` runs grep, rg and agentread live and shows what each one would send your agent |
| **In your browser, nothing to install** | [![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/heyytars/agentread?quickstart=1) opens a terminal with the demo already running on Django |
| **Replay, no install** | [Pick a search and watch both run](https://heyytars.github.io/agentread/demo.html) |

## Install

```sh
pipx install git+https://github.com/heyytars/agentread    # needs Python 3.9+ and ripgrep
agentread demo "TODO"                                     # try it on the repo you are in
```

## What your agent runs

```sh
agentread grep "QuerySet"          # ranked hits, best files first, 2 lines each
agentread read src/db.py 40-120    # a line range, at most 200 lines per call
agentread name settings            # files by name
agentread outline src/db.py        # headings and definitions
agentread keys .env STRIPE_KEY     # is it set? exit 0 or 1, never prints the value
agentread raw -rn foo src          # grep-compatible, no cap, for when you need everything
```

Tell your agent once, in `CLAUDE.md` or `AGENTS.md`:

```
Search with `agentread grep REGEX DIR` and read with `agentread read FILE A-B`.
Check a .env key with `agentread keys FILE NAME`. Use `agentread raw` only for full grep output.
```

## Secrets

Whatever a command prints goes to your model provider and into the session log. `agentread` never lists, searches or prints files like `.env`, `*.pem` and `id_rsa`, and replaces secret-shaped strings in other files with `[REDACTED]`. A hook can also stop an agent from running `cat .env` in the first place.

<details>
<summary>Claude Code and Hermes hook setup, and exactly what it blocks</summary>

Claude Code, in `.claude/settings.json`:

```json
{ "hooks": { "PreToolUse": [ { "matcher": "Bash|Read",
    "hooks": [{ "type": "command", "command": "agentread-claude-hook" }] } ] } }
```

Hermes Agent: copy `integrations/hermes/` into your plugins folder as `agentread-guard`.

| Command | Result |
|---|---|
| `cat .env`, `grep KEY .env`, `Read .env` | blocked, with the `agentread keys` command to use instead |
| `grep -c KEY .env`, `grep -l KEY .env`, `cat .env \| wc -l` | allowed (counts show presence, not values) |
| `grep -o '^[A-Z_]*' .env` | allowed (key names only) |
| `grep -o 'KEY=.*' .env` | blocked (can reach a value) |

The secret rule is always on and cannot be bypassed. An optional second rule blocks unbounded `grep -r`, `find` and `cat` in folders you list in `AGENTREAD_GUARD_DIRS`, and points the agent at the `agentread` equivalent. Exempt real code repos with `AGENTREAD_GUARD_EXEMPT`. `AGENTREAD_BYPASS=1` skips only that second rule.
</details>

## Honest limits

- **Not faster than `rg`.** About 0.24 s per search against 0.10 s, because Python starts up.
- **Most searches are small.** On the author's own agent logs (202 real calls) the median search saved 174 tokens. The savings come from the 1 in 4 searches that would have returned over 2,000 tokens, and those were 91% of the total. The demo says so when a search is small.
- **The guard is a seatbelt, not a sandbox.** It checks the commands an agent types. It cannot see inside `bash -c "..."` or a script the agent writes, and it doesn't cover Claude Code's Grep tool.
- **It searches text, not meaning.** No index, no embeddings. Literal and regex search, powered by ripgrep.
- Windows is untested. `.doc`, `.rtf` and `.pages` need macOS. PDFs need `pdftotext`. DOCX and ODT work everywhere.

<details>
<summary>Check the claims yourself</summary>

Every number in this README comes from a script in this repo, run on a public checkout.

```sh
git clone --depth 1 https://github.com/django/django.git /tmp/django
python scripts/verify_recall.py /tmp/django   # 120 sampled searches vs a plain Python scan of the same files
python scripts/bench.py /tmp/django QuerySet TODO "def get_"   # characters and time: grep, rg, agentread
python scripts/capture_demo.py /tmp/django && python scripts/make_assets.py   # rebuilds the animation and cards
```

The recorded outputs are in [`docs/evidence/`](docs/evidence). Tokens are estimated as characters / 3.8. The 30,000-character cap is an assumption about your agent's tool, set with `BENCH_CAP`. `raw` mirrors the grep installed on your machine, and 17 flag combinations are compared against it on every CI run on Linux and macOS.

</details>

<details>
<summary>Development</summary>

```sh
pip install -e ".[test]" && pytest
python scripts/leak_scan.py      # nothing personal or secret-shaped may be committed
```

Tests use synthetic fixtures only. CI runs Linux and macOS on Python 3.9, 3.11 and 3.12. See [CONTRIBUTING](CONTRIBUTING.md) and [SECURITY](SECURITY.md).
</details>

MIT

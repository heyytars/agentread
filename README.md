<h1 align="center">Search tool for coding agents that doesn't burn your tokens or read your secrets.</h1>

<p align="center">
  <img src="https://raw.githubusercontent.com/heyytars/agentread/main/docs/assets/banner.png?v=696d249ca1" width="640" alt="agentread">
</p>

<p align="center">
  <a href="https://github.com/heyytars/agentread/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/heyytars/agentread/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-3ddc84?labelColor=101412">
  <img alt="MIT" src="https://img.shields.io/badge/license-MIT-3ddc84?labelColor=101412">
  <img alt="Linux and macOS" src="https://img.shields.io/badge/linux%20%7C%20macOS-tested-3ddc84?labelColor=101412">
</p>

## Demo

<h2 align="center">Same search on Django: grep sends up to 3,821,379 characters, agentread at most 1,346.</h2>

<p align="center">
  <img src="https://raw.githubusercontent.com/heyytars/agentread/main/docs/assets/hero.gif?v=7118ba0b02" width="880" alt="Animated side by side of grep and agentread running the same search on the Django repo">
</p>

## Context window

<h2 align="center">One grep search can take 5x your agent's whole context window. agentread takes about 0.2%.</h2>

<p align="center">
  <img src="https://raw.githubusercontent.com/heyytars/agentread/main/docs/assets/context.png?v=5edfe4e9d0" width="880" alt="Bars showing one search as a share of a 200K-token context window, grep against agentread">
</p>

## Results

<h2 align="center">95% less to read. No file missed in 120 checks. 0.37s a search.</h2>

<p align="center">
  <img src="https://raw.githubusercontent.com/heyytars/agentread/main/docs/assets/stats.png?v=754f0c1472" width="880" alt="Three number cards: output reduction, files matched against an independent check, seconds per search">
</p>

## Search quality

<h2 align="center">Finds the right file first 87% of the time, in the top 10 100%. Ties greeg, beats Semble and rg.</h2>

<p align="center">
  <img src="https://raw.githubusercontent.com/heyytars/agentread/main/docs/assets/quality.png?v=3beb60e752" width="880" alt="Bar chart of four search tools on finding where a name is defined, with output size and time">
</p>

A tie with greeg on the first file, ahead from there, and half the output. greeg is faster.

## Completeness

<h2 align="center">Cutting the output didn't cost completeness: 120 of 120 searches found every file.</h2>

<p align="center">
  <img src="https://raw.githubusercontent.com/heyytars/agentread/main/docs/assets/parity.png?v=c0c5372c68" width="880" alt="Three cards: searches matching an independent scan, files counted for one search, raw flag combinations matching grep">
</p>

Need everything? `agentread raw` is grep-compatible, uncapped.

## Try it

| 💻 Your code | 🌐 Your browser | ▶️ No install |
|---|---|---|
| `agentread demo "TODO"` | [![Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/heyytars/agentread?quickstart=1) | [Replay](https://heyytars.github.io/agentread/demo.html) |

```sh
pipx install agentread    # Python 3.9+ and ripgrep (brew install ripgrep)
```

## How it works

<h2 align="center">Your agent reads 1,346 characters, not 215,277.</h2>

<p align="center">
  <img src="https://raw.githubusercontent.com/heyytars/agentread/main/docs/assets/flow.png?v=930471bce7" width="880" alt="Three boxes: your agent asks, agentread finds, ranks, caps and hides secrets, your agent reads the short result">
</p>

## Secrets

<h2 align="center">cat .env is blocked. Key names are still one command away.</h2>

<p align="center">
  <img src="https://raw.githubusercontent.com/heyytars/agentread/main/docs/assets/secrets.png?v=8d884501cb" width="880" alt="Two terminal cards: cat .env blocked, agentread keys listing key names as set or empty">
</p>

## Honest limits

- Not the fastest: 0.1 to 0.5 s a search because it reads live. greeg answers in 0.01 s from a prebuilt index.
- The quality test covers one task, finding where a name is defined, in four codebases. Semble is built for plain-English questions and is not at its best on it.
- Most searches are small. The win is the few that aren't.
- Shows the best 15 files, 2 lines each. Hits further down are counted and one command away.
- The guard is a seatbelt, not a sandbox.

<details>
<summary>Commands</summary>

```sh
agentread grep "QuerySet"          # ranked hits, 2 lines per file
agentread read src/db.py 40-120    # a line range, 200 lines max
agentread name settings            # files by name
agentread outline src/db.py        # headings and definitions
agentread keys .env STRIPE_KEY     # set or empty, never the value
agentread raw -rn foo src          # grep-compatible, no cap
```

Tell your agent once, in `CLAUDE.md` or `AGENTS.md`:

```
Search with `agentread grep REGEX DIR` and read with `agentread read FILE A-B`.
Check a .env key with `agentread keys FILE NAME`.
```
</details>

<details>
<summary>Claude Code and Hermes hook</summary>

```json
{ "hooks": { "PreToolUse": [ { "matcher": "Bash|Read",
    "hooks": [{ "type": "command", "command": "agentread-claude-hook" }] } ] } }
```

Hermes Agent: copy `integrations/hermes/` into your plugins folder as `agentread-guard`.

| Command | Result |
|---|---|
| `cat .env`, `grep KEY .env`, `Read .env` | blocked |
| `grep -c KEY .env`, `cat .env \| wc -l`, `grep -o '^[A-Z_]*' .env` | allowed (counts and key names) |
| `grep -o 'KEY=.*' .env` | blocked (can reach a value) |

The secret rule can't be bypassed. An optional second rule blocks unbounded `grep -r`, `find` and `cat` in folders listed in `AGENTREAD_GUARD_DIRS`. Exempt code repos with `AGENTREAD_GUARD_EXEMPT`. `AGENTREAD_BYPASS=1` skips only that second rule. It cannot see inside `bash -c "..."` or scripts an agent writes, and it doesn't cover Claude Code's Grep tool.
</details>

<details>
<summary>Check the numbers yourself</summary>

Every number above is produced by a script in this repo, on a public checkout. Recorded outputs are in [`docs/evidence`](https://github.com/heyytars/agentread/blob/main/docs/evidence).

```sh
git clone --depth 1 https://github.com/django/django.git /tmp/django
python scripts/verify_recall.py /tmp/django     # 120 searches vs a plain Python scan
python scripts/bench.py /tmp/django QuerySet TODO "def get_"
python scripts/bench_quality.py /tmp/django --split holdout     # add GREEG=... SEMBLE=... to include them
python scripts/quality_report.py django=run.json --out report    # pooled numbers, intervals, paired tests
python scripts/capture_demo.py /tmp/django && python scripts/make_assets.py && python scripts/make_brand.py && python scripts/pin_readme_images.py
```

Tokens are estimated as characters / 3.8. The 200K window and 30,000-character cap are example sizes. On the author's own agent logs (202 real calls) the median search saved 174 tokens, and the biggest 1 in 4 searches were 91% of the savings. Windows is untested, `.doc` and `.rtf` need macOS, PDFs need `pdftotext`. It searches text, not meaning.
</details>

<details>
<summary>Development</summary>

```sh
pip install -e ".[test]" && pytest && python scripts/leak_scan.py
```

Synthetic fixtures only. CI runs Linux and macOS on Python 3.9, 3.11 and 3.12. [CONTRIBUTING](https://github.com/heyytars/agentread/blob/main/CONTRIBUTING.md), [SECURITY](https://github.com/heyytars/agentread/blob/main/SECURITY.md).
</details>

<p align="center"><sub>MIT</sub></p>

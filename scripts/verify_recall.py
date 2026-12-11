#!/usr/bin/env python3
"""Verify agentread against an independent oracle on any public checkout. Reproducible by anyone.

    git clone --depth 1 https://github.com/django/django.git /tmp/django
    python scripts/verify_recall.py /tmp/django

The oracle never touches ripgrep or agentread: it takes the file list from `git ls-files`, applies the
documented skip rules (hidden folders, built-in noise folders, secret names, >2 MB, binary) and scans
with plain Python. Two checks per sampled token:
  1. `agentread raw -rlF TOKEN .`  mirrors `grep -r`: it must return exactly the tracked text files that
                                   contain the token (hidden files and noise folders included).
  2. `agentread grep TOKEN`        smart mode: skips hidden, .gitignore'd, noise, secret, binary and >2 MB
                                   files and is smart-case (all-lowercase token = case-insensitive). Every
                                   file it names must be an oracle file, and the total it reports must equal
                                   the oracle's count exactly. (It prints at most 15 files and says how many
                                   more there are.)
Exit 0 only if every check matches.
"""
import fnmatch
import os
import random
import re
import subprocess
import sys

from agentread import cli

root = os.path.abspath(sys.argv[1])
N = int(sys.argv[2]) if len(sys.argv) > 2 else 60
os.chdir(root)

tracked = subprocess.run(["git", "ls-files", "-z"], capture_output=True, text=True, check=True).stdout.split("\0")
noise = set(cli.DEFAULT_IGNORE)


def eligible(path):
    parts = path.split("/")
    if any(p.startswith(".") for p in parts):
        return False
    if any(fnmatch.fnmatch(p, g) for p in parts for g in noise):
        return False
    if any(fnmatch.fnmatch(parts[-1], g) for g in cli.SECRET_NAMES) and not any(
            fnmatch.fnmatch(parts[-1], g) for g in cli.SECRET_ALLOW):
        return False
    if os.path.splitext(path)[1].lower() in cli.DOC_EXTRACT | cli.MEDIA_EXT:
        return False
    try:
        if os.path.getsize(path) > 2 * 1024 * 1024:
            return False
    except OSError:
        return False
    return True


def is_secret(path):
    b = os.path.basename(path)
    return any(fnmatch.fnmatch(b, g) for g in cli.SECRET_NAMES) and not any(fnmatch.fnmatch(b, g) for g in cli.SECRET_ALLOW)


ignored = set(subprocess.run(["git", "check-ignore", "--no-index", "--stdin", "-z"], input="\0".join(t for t in tracked if t),
                             capture_output=True, text=True).stdout.split("\0"))        # .gitignore applies to smart mode
texts, every = {}, {}              # texts: smart-mode universe; every: grep -r universe (tracked text files)
for f in tracked:
    if not f or is_secret(f):
        continue
    try:
        b = open(f, "rb").read()
    except OSError:
        continue
    if b"\0" in b[:65536]:
        continue
    t = b.decode("utf-8", "replace")
    every[f] = t
    if eligible(f) and f not in ignored:
        texts[f] = t
print(f"oracle: {len(texts)} files for smart mode, {len(every)} tracked text files for raw mode "
      f"({len([t for t in tracked if t])} tracked)")

index = {}
for f, t in texts.items():
    for w in set(re.findall(r"[A-Za-z_][A-Za-z0-9_]{7,}", t)):
        index.setdefault(w, set()).add(f)
rnd = random.Random(20261211)
bands = {"rare (1-3 files)": (1, 3), "mid (4-15 files)": (4, 15), "common (16-400 files)": (16, 400)}
sample = []
for label, (lo, hi) in bands.items():
    pool = sorted(w for w, fs in index.items() if lo <= len(fs) <= hi)
    sample += [(label, w) for w in rnd.sample(pool, min(N // 3, len(pool)))]


def ar(*args):
    return subprocess.run([sys.executable, "-m", "agentread", *args], capture_output=True, text=True,
                          env=dict(os.environ, AGENTREAD_ROOT=root))


bad = 0
tally = {k: [0, 0, 0, 0] for k in bands}          # raw_ok, grep_precise, grep_complete_when_in_cap, n
for label, tok in sample:
    want_raw = {f for f, t in every.items() if tok in t}
    fold = tok == tok.lower()                              # smart-case
    want = {f for f, t in texts.items() if (tok in t.lower() if fold else tok in t)}
    got_raw = {l[2:] if l.startswith("./") else l for l in ar("raw", "-rlF", tok, ".").stdout.split("\n") if l}
    got_raw &= set(every)                                  # ignore untracked paths such as .git internals
    out = ar("grep", tok).stdout
    listed = set(re.findall(r"^(\S.*?)  \(\d+ hits?\)", out, re.M))
    more = re.search(r"\+(\d+) more files \(total (\d+)\): (.*)$", out, re.M)
    overflow = []
    if more:
        overflow = [n for n in more.group(3).split(", ")[:-1]]      # last name may be cut by the line width
        total = int(more.group(2))
    else:
        total = len(listed)
    tally[label][3] += 1
    if got_raw == want_raw:
        tally[label][0] += 1
    else:
        bad += 1
        print(f"RAW MISMATCH {tok!r}: missing={len(want_raw - got_raw)} extra={len(got_raw - want_raw)}")
    if listed <= want and set(overflow) <= want:
        tally[label][1] += 1
    else:
        bad += 1
        print(f"GREP FALSE HIT {tok!r}: {sorted(listed - want)[:3]}")
    if total == len(want):                         # the tool must report the true number of matching files
        tally[label][2] += 1
    else:
        bad += 1
        print(f"GREP TOTAL WRONG {tok!r}: reported {total}, oracle {len(want)}")

print(f"\n{'band':24}{'tokens':>7}{'raw == oracle':>15}{'grep no false hit':>19}{'reported total == oracle':>23}")
for label, (a, b, c, n) in tally.items():
    print(f"{label:24}{n:>7}{a:>10}/{n:<4}{b:>14}/{n:<4}{c:>18}/{n:<4}")
total = sum(v[3] for v in tally.values())
print(f"\n{'ALL MATCH' if not bad else str(bad) + ' MISMATCH(ES)'} over {total} tokens, {len(texts)} files")
sys.exit(1 if bad else 0)

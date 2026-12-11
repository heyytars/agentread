#!/usr/bin/env python3
"""Reproducible output-size and speed comparison on any checkout.

    python scripts/bench.py /path/to/repo "TODO" "QuerySet" "def get_" ...

For each query it runs what an agent usually runs (`grep -rn Q .` and `rg -n Q`) and `agentread grep Q`,
and reports characters returned and wall time. Tokens are estimated as chars / 3.8 (a rough average for
code and prose, not a tokenizer). Agent tools usually truncate shell output, so the table also shows the
raw size cut at CAP chars; CAP is an assumption you can change with BENCH_CAP (default 30000).
"""
import os
import subprocess
import sys
import time

root = os.path.abspath(sys.argv[1])
queries = sys.argv[2:] or ["TODO", "QuerySet", "def get_", "ValidationError", "deprecated"]
CAP = int(os.environ.get("BENCH_CAP", "30000"))
env = dict(os.environ, AGENTREAD_ROOT=root)


def timed(cmd):
    t = time.time()
    r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, errors="replace", env=env)
    return len(r.stdout), time.time() - t


print(f"corpus: {os.path.basename(root)}\ncap assumption: {CAP:,} chars   tokens = chars / 3.8\n")
print(f"{'query':18}{'grep -rn chars':>16}{'rg -n chars':>14}{'agentread chars':>17}{'grep s':>8}{'rg s':>7}{'agentread s':>13}")
tot = {"g": 0, "gc": 0, "r": 0, "rc": 0, "a": 0}
for q in queries:
    g, gt = timed(["grep", "-rnI", "--exclude-dir=.git", q, "."])
    r, rt = timed(["rg", "-n", q])
    a, at = timed([sys.executable, "-m", "agentread", "grep", q])
    tot["g"] += g; tot["gc"] += min(g, CAP); tot["r"] += r; tot["rc"] += min(r, CAP); tot["a"] += a
    print(f"{q:18}{g:>16,}{r:>14,}{a:>17,}{gt:>8.2f}{rt:>7.2f}{at:>13.2f}")
n = len(queries)
print(f"\ntotal chars   grep {tot['g']:,}   rg {tot['r']:,}   agentread {tot['a']:,}")
print(f"with output cut at {CAP:,} chars: grep {tot['gc']:,}   rg {tot['rc']:,}   agentread {tot['a']:,}")
for name, k in (("grep", "gc"), ("rg", "rc")):
    saved = tot[k] - tot["a"]
    print(f"agentread vs capped {name}: {100 * saved / tot[k]:.0f}% fewer chars  ({saved / 3.8:,.0f} tokens over {n} queries, {saved / 3.8 / n:,.0f} per query)")

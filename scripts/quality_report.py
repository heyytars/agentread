#!/usr/bin/env python3
"""Pool several bench_quality.py --json runs into one report (and one merged evidence file).

    python scripts/quality_report.py django=h_django.json tokio=h_tokio.json ... --out docs/evidence/quality-holdout

Prints hit@1/3/10 with 95% Wilson intervals, median output size and time, and an exact two-sided paired
sign test of agentread against every rival (only names where exactly one of the two tools hit count).
Writes <out>.json (per-name results, every number below can be recomputed from it) and <out>.txt.
"""
import argparse
import json
import math
import statistics


def hit(x, k):
    return bool(x["rank"] and x["rank"] <= k)


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def sign_test(a, b):
    only_a = sum(1 for x, y in zip(a, b) if x and not y)
    only_b = sum(1 for x, y in zip(a, b) if y and not x)
    m = only_a + only_b
    if m == 0:
        return only_a, only_b, 1.0
    k = min(only_a, only_b)
    return only_a, only_b, min(1.0, 2 * sum(math.comb(m, i) for i in range(k + 1)) / 2 ** m)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", help="corpus=path/to/bench.json")
    ap.add_argument("--out", help="write <out>.json and <out>.txt")
    ap.add_argument("--meta", help="free text appended to the report (tool versions, corpus commits)")
    a = ap.parse_args()
    runs = {}
    for spec in a.runs:
        name, _, path = spec.partition("=")
        runs[name] = json.load(open(path))
    tools = list(next(iter(runs.values()))["per_name"])
    pooled = {t: [x for r in runs.values() for x in r["per_name"][t]] for t in tools}
    n = len(pooled[tools[0]])
    lines = [f"pooled over {n} sealed names: " + ", ".join(f"{c} {len(r['per_name'][tools[0]])}" for c, r in runs.items()),
             "", f"{'tool':10} {'hit@1':>20} {'hit@3':>20} {'hit@10':>20} {'median chars':>13} {'median s':>9}"]
    summary = {}
    for t in tools:
        cells, s = [], {}
        for k in (1, 3, 10):
            c = sum(hit(x, k) for x in pooled[t])
            lo, hi = wilson(c, n)
            cells.append(f"{c / n:5.1%} [{lo:4.0%}-{hi:4.0%}]")
            s[f"hit@{k}"] = c / n
        s["chars"] = statistics.median(x["chars"] for x in pooled[t])
        s["secs"] = statistics.median(x["secs"] for x in pooled[t])
        summary[t] = s
        lines.append(f"{t:10} {cells[0]:>20} {cells[1]:>20} {cells[2]:>20} {s['chars']:13,.0f} {s['secs']:9.2f}")
    sign = {}
    lines += ["", "paired, agentread against each rival: names where only one of the two hit, exact two-sided p"]
    for r in (t for t in tools if t != "agentread"):
        for k in (1, 3, 10):
            oa, ob, p = sign_test([hit(x, k) for x in pooled["agentread"]], [hit(x, k) for x in pooled[r]])
            sign[f"{r}|{k}"] = {"only_agentread": oa, "only_rival": ob, "p": p}
            lines.append(f"  vs {r:8} hit@{k:<2}: only agentread {oa:3}, only {r} {ob:3}, p = {p:.4f}")
    lines += ["", "median output chars and seconds per corpus:"]
    for c, r in runs.items():
        cells = "   ".join(f"{t} {statistics.median(x['chars'] for x in r['per_name'][t]):,.0f}ch {statistics.median(x['secs'] for x in r['per_name'][t]):.2f}s" for t in tools)
        lines.append(f"  {c:9} {cells}")
    if a.meta:
        lines += ["", a.meta]
    text = "\n".join(lines)
    print(text)
    if a.out:
        open(a.out + ".txt", "w").write(text + "\n")
        json.dump({"n": n, "summary": summary, "sign": sign, "per_corpus": {c: r["per_name"] for c, r in runs.items()}}, open(a.out + ".json", "w"))


if __name__ == "__main__":
    main()

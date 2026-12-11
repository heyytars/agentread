#!/usr/bin/env python3
"""Search QUALITY benchmark: "where is NAME defined?", scored against an independent oracle.

    git clone --depth 1 https://github.com/django/django.git /tmp/django
    python scripts/bench_quality.py /tmp/django --split dev          # tune on dev and tune, never on test or holdout
    python scripts/bench_quality.py /tmp/django --split holdout      # sealed: look at the aggregate once, report it

Oracle: Python's own `ast` module over every tracked .py file. A name's defining files are the files with a
`class NAME` or `def NAME` (methods included). No search tool is involved in building the answer key.

Task: an agent types the plain search for NAME. Credit goes to a tool only for what the agent would SEE:
  * hit@k   : a defining file is among the first k distinct files the tool lists
  * visible : a defining file is inside the output the agent receives (rg/grep are cut at CAP chars,
              the way agent harnesses cut shell output)
Names: 5+ letters, not dunder, 1 to 3 defining files, picked with a fixed seed, split 50/50 dev/test.

Tools (rivals are optional, set the env var to include them):
  agentread   the current checkout            rg-sort   `rg -nw --sort path NAME`, cut at CAP chars
  GREEG=/path/to/greeg                        `greeg NAME`
  SEMBLE=/path/to/semble                      `semble search NAME .`
"""
import argparse
import ast
import json
import os
import random
import re
import statistics
import subprocess
import sys
import time

CAP = int(os.environ.get("BENCH_CAP", "30000"))
SEED, N_PER_SPLIT = 20261211, int(os.environ.get("BENCH_N", "75"))


EXTS = {"py": ("*.py",), "rust": ("*.rs",), "go": ("*.go",), "ts": ("*.ts", "*.tsx", "*.js", "*.jsx", "*.mjs", "*.cjs")}
DEF_NODES = {
    "rust": {"function_item", "struct_item", "enum_item", "trait_item", "type_item", "const_item", "static_item", "union_item"},      # no mod_item: `mod x;` only declares, the code is in x.rs
    "go": {"function_declaration", "method_declaration", "type_spec"},
    "ts": {"function_declaration", "class_declaration", "abstract_class_declaration", "interface_declaration",
           "type_alias_declaration", "enum_declaration", "method_definition", "generator_function_declaration"},
}


def _ts_parsers(lang):
    from tree_sitter import Language, Parser
    if lang == "rust":
        import tree_sitter_rust as m
        return {"": Parser(Language(m.language()))}
    if lang == "go":
        import tree_sitter_go as m
        return {"": Parser(Language(m.language()))}
    import tree_sitter_typescript as m
    return {"": Parser(Language(m.language_typescript())), "x": Parser(Language(m.language_tsx()))}


def oracle(root, lang="py"):
    """name -> set of files that define it, from a real parser (ast for Python, tree-sitter for the rest)."""
    files = subprocess.run(["git", "ls-files", "-z", "--"] + list(EXTS[lang]), cwd=root, capture_output=True, text=True, check=True).stdout.split("\0")
    defs = {}
    parsers = None if lang == "py" else _ts_parsers(lang)
    for f in filter(None, files):
        try:
            raw = open(os.path.join(root, f), "rb").read()
            if len(raw) > 2_000_000:
                continue
        except OSError:
            continue
        if lang == "py":
            try:
                tree = ast.parse(raw.decode("utf-8"))
            except (SyntaxError, UnicodeDecodeError, ValueError):
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    defs.setdefault(node.name, set()).add(f)
            continue
        parser = parsers["x"] if (f.endswith((".tsx", ".jsx")) and "x" in parsers) else parsers[""]
        stack = [parser.parse(raw).root_node]
        while stack:
            n = stack.pop()
            hit = n.type in DEF_NODES[lang]
            if lang == "ts" and n.type == "variable_declarator":            # const foo = () => ... / function () {}
                v = n.child_by_field_name("value")
                hit = bool(v) and v.type in ("arrow_function", "function_expression", "function")
            if hit:
                nm = n.child_by_field_name("name")
                if nm is not None:
                    defs.setdefault(raw[nm.start_byte:nm.end_byte].decode("utf-8", "replace"), set()).add(f)
            stack.extend(n.children)
    return defs


BANDS = (("rare", 1, 5), ("mid", 6, 40), ("common", 41, 10**9))      # how many tracked text files mention the name


def usage_counts(root, wanted):
    """Files that contain each name as a whole word, by plain Python tokenising (no search tool involved)."""
    counts = dict.fromkeys(wanted, 0)
    for f in subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, text=True).stdout.split("\0"):
        p = os.path.join(root, f)
        try:
            if not f or os.path.getsize(p) > 2_000_000:
                continue
            text = open(p, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        for tok in set(re.findall(r"\w+", text)) & wanted:
            counts[tok] += 1
    return counts


def pick(defs, split, root):
    names = sorted(n for n, fs in defs.items() if len(n) >= 5 and not n.startswith("__") and 1 <= len(fs) <= 3)
    random.Random(SEED).shuffle(names)
    counts = usage_counts(root, set(names))
    out, per = [], N_PER_SPLIT // 3
    for _, lo, hi in BANDS:
        band = [n for n in names if lo <= counts[n] <= hi]
        slot = {"dev": 0, "test": 1, "tune": 2, "holdout": 3}.get(split)      # disjoint slices of the same shuffled list
        out += band[slot * per:(slot + 1) * per] if slot is not None else band[:6 * per]
    return out, counts


def sh(cmd, cwd):
    t = time.time()
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace", timeout=120)
    return p.stdout, time.time() - t


def dedupe(seq):
    seen, out = set(), []
    for x in seq:
        x = x[2:] if x.startswith("./") else x
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def run_agentread(name, root):
    out, dt = sh([sys.executable, "-m", "agentread", "grep", name, "."], root)
    files = [m.group(1) for m in re.finditer(r"^(\S.*?)  \(\d+ hits?\)$", out, re.M)]
    tail = re.search(r"^\.\.\. \+\d+ more files \(total \d+\): (.*)$", out, re.M)
    if tail:
        files += [x.strip() for x in tail.group(1).split(", ")]
    return dedupe(files), len(out), dt


def run_rg(name, root):
    out, dt = sh(["rg", "-nw", "--sort", "path", name, "."], root)
    cut = out[:CAP]
    files = [l.split(":", 1)[0] for l in cut.splitlines() if ":" in l]
    return dedupe(files), len(cut), dt


def run_greeg(name, root):
    out, dt = sh([os.environ["GREEG"], name], root)
    files = []
    for l in out.splitlines():
        m = re.match(r"^([\w./@+-]+\.\w+)(\s+\[\w+\])?\s*$", l) if l and not l[0].isspace() else None
        if m:
            files.append(m.group(1))
    return dedupe(files), len(out), dt


def run_semble(name, root):
    out, dt = sh([os.environ["SEMBLE"], "search", name, "."], root)
    i = out.find("{")
    try:
        data = json.loads(out[i:]) if i >= 0 else {"results": []}
    except json.JSONDecodeError:
        data = {"results": []}
    return dedupe([r["file_path"] for r in data.get("results", [])]), len(out), dt


TOOLS = {"agentread": run_agentread, "rg-sort": run_rg}
if os.environ.get("GREEG"):
    TOOLS["greeg"] = run_greeg
if os.environ.get("SEMBLE"):
    TOOLS["semble"] = run_semble


def score(files, truth):
    for i, f in enumerate(files, 1):
        if f in truth:
            return i
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--split", choices=("dev", "test", "tune", "holdout", "all"), default="dev")
    ap.add_argument("--tools", default=",".join(TOOLS))
    ap.add_argument("--lang", choices=sorted(EXTS), default="py", help="language of the definitions to look for")
    ap.add_argument("--json", help="write per-name results here")
    a = ap.parse_args()
    root = os.path.abspath(a.root)
    defs = oracle(root, a.lang)
    names, counts = pick(defs, a.split, root)
    tools = [t for t in a.tools.split(",") if t in TOOLS]
    print(f"corpus {os.path.basename(root)} ({a.lang}): {len(defs)} defined names in oracle; split={a.split} n={len(names)} cap={CAP}")
    res = {t: [] for t in tools}
    for t in tools:
        if t in ("greeg", "semble"):                            # warm the index so cold start is not scored as quality
            TOOLS[t](names[0], root)
        for n in names:
            files, chars, dt = TOOLS[t](n, root)
            res[t].append({"name": n, "rank": score(files, defs[n]), "chars": chars, "secs": dt, "listed": len(files), "used_in": counts[n]})
    print(f"\n{'tool':10} {'hit@1':>7} {'hit@3':>7} {'hit@10':>7} {'seen':>7} {'median chars':>13} {'median s':>9}")
    rows = {}
    for t in tools:
        r = res[t]
        k = lambda m: sum(1 for x in r if x["rank"] and x["rank"] <= m) / len(r)
        seen = sum(1 for x in r if x["rank"]) / len(r)
        rows[t] = dict(h1=k(1), h3=k(3), h10=k(10), seen=seen, chars=statistics.median(x["chars"] for x in r), secs=statistics.median(x["secs"] for x in r))
        v = rows[t]
        print(f"{t:10} {v['h1']:7.0%} {v['h3']:7.0%} {v['h10']:7.0%} {v['seen']:7.0%} {v['chars']:13,.0f} {v['secs']:9.2f}")
    print("\nby how widely the name is used (files that mention it):")
    print(f"{'band':8} {'n':>3}  " + "  ".join(f"{t:>9}" for t in tools) + "   (hit@3)")
    for b, lo, hi in BANDS:
        cells = []
        for t in tools:
            r = [x for x in res[t] if lo <= x["used_in"] <= hi]
            cells.append(f"{sum(1 for x in r if x['rank'] and x['rank'] <= 3) / len(r):9.0%}" if r else f"{'-':>9}")
        n = len([x for x in res[tools[0]] if lo <= x["used_in"] <= hi])
        print(f"{b:8} {n:3}  " + "  ".join(cells))
    if a.json:
        json.dump({"split": a.split, "n": len(names), "cap": CAP, "rows": rows, "per_name": res}, open(a.json, "w"))
    print(f"\nhit@k = a defining file is in the first k files the tool lists. seen = anywhere in what the agent receives.")


if __name__ == "__main__":
    main()

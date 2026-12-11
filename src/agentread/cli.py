#!/usr/bin/env python3
"""agentread: token-capped file search and reading for coding agents.

  agentread map [dir]              folders (file count, last edit) + files (1-line gist)
  agentread grep <regex> [dir]     ranked hits: best files first, max 2 lines each
  agentread name <text> [dir]      files whose name contains text, newest first
  agentread outline <file>         headings / defs with line numbers (shape of a big file)
  agentread read <file> [a-b]      a line range (default 1-80, max 200 lines per call)
  agentread recent [dir] [days]    files changed in the last N days (default 3)
  agentread raw [grep-flags] RX P  grep-compatible mode: same flags, same exit codes, unfiltered
                               output (use for scripts/pipelines; -r/-R, -c, -l, -L, -q, -v, -o,
                               -x, -w, -i, -F, -E, -A/-B/-C, -m, --include/--exclude, -e, -f,
                               stdin). Skips secret-named files (AGENTREAD_RAW_SECRETS=1 to include).
  agentread keys <file> [NAME]     names-only view of a secret/.env file: KEY set|empty, never values
                               (with NAME: exit 0 if set, 1 if empty/missing)
  agentread demo QUERY [DIR]    run grep, rg and agentread live on your code and compare what each sends
  agentread doctor                 self-check

Flags: -n N (hit cap, max 50)   -i (ignore case)   -w (whole word)   -F (fixed string)
Paths are relative to the project root unless absolute or ~. Exit 0 = results, 1 = none, 2 = error.
No index, no daemon: every call reads the live tree, so it cannot go stale.
Noise and secrets are skipped via the project root/.ignore; secret files are never printed.
"""
import fnmatch
from concurrent.futures import ThreadPoolExecutor
import os
import re
import shutil
import subprocess
import sys
import time

def _default_root():
    """AGENTREAD_ROOT, else the git root above the current folder, else the current folder."""
    env = os.environ.get("AGENTREAD_ROOT")
    if env:
        return os.path.realpath(os.path.expanduser(env))
    start = cur = os.path.realpath(os.getcwd())
    while True:
        if os.path.exists(os.path.join(cur, ".git")):
            return cur
        up = os.path.dirname(cur)
        if up == cur:
            return start
        cur = up


ROOT = _default_root()
IGN = os.path.join(ROOT, ".ignore")
CAP = 15
MAX_CAP = 50
MAX_READ = 200
LINE_W = 160
OUT_BUDGET = 8000          # hard ceiling on bytes printed per call (~2K tokens)
RG_TIMEOUT = 25
DOC_EXT = {".md", ".txt", ".rst"}
TEXT_EXT = DOC_EXT | {".py", ".sh", ".json", ".csv", ".ts", ".tsx", ".js", ".mjs", ".cjs", ".html",
                      ".css", ".yaml", ".yml", ".toml", ".sql", ".astro", ".go", ".rs", ".swift"}

# Secret files: refused even if .ignore is edited or the path is given explicitly.
SECRET_NAMES = [".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*",
                ".npmrc", ".netrc", "auth.json", "token.json", "*credentials*.json",
                "service-account*.json", "*.keystore", ".pgpass", ".git-credentials"]
SECRET_ALLOW = ["*.example", "*.sample", "*.template"]
# Secret-looking values: redacted from every line agentread prints.
SECRET_RX = re.compile(
    r"(sk-[A-Za-z0-9_\-]{16,}|sk_(?:live|test)_[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|"
    r"github_pat_[A-Za-z0-9_]{20,}|xox[abprs]-[A-Za-z0-9\-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{30,}|"
    r"eyJ[A-Za-z0-9_\-]{15,}\.[A-Za-z0-9_\-]{15,}\.[A-Za-z0-9_\-]{10,}|re_[A-Za-z0-9]{20,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----)"
    r"|((?:api[_-]?key|secret|token|password|passwd|pwd)[\"']?\s*[:=]\s*[\"']?)([^\s\"',;]{6,})",
    re.I)

_out = 0


def redact(s):
    return SECRET_RX.sub(lambda m: (m.group(2) + "[REDACTED]") if m.group(2) else "[REDACTED]", s)


def emit(s=""):
    """Print within the per-call byte budget; stop cleanly once it is spent."""
    global _out
    s = redact(s)
    if _out + len(s) + 1 > OUT_BUDGET:
        print("... output budget reached, narrow the query or directory")
        sys.stdout.flush()
        os._exit(0)
    _out += len(s) + 1
    print(s)


def die(msg, code=2):
    print(f"agentread: {msg}")
    sys.exit(code)


def is_secret(path):
    b = os.path.basename(path)
    if any(fnmatch.fnmatch(b, p) for p in SECRET_ALLOW):
        return False
    return any(fnmatch.fnmatch(b, p) for p in SECRET_NAMES)


def find_rg():
    cand = [shutil.which("rg"), "/opt/homebrew/bin/rg", "/usr/local/bin/rg", "/usr/bin/rg"]
    return next((c for c in cand if c and os.access(c, os.X_OK)), None)


RG = find_rg()


DOC_EXTRACT = {".pdf", ".docx", ".doc", ".rtf", ".odt", ".pages"}
MEDIA_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".tif", ".tiff", ".bmp",
             ".mp4", ".mov", ".mp3", ".wav", ".m4a"}
DOC_GLOBS = [g for e in DOC_EXTRACT for g in ("*" + e, "*" + e.upper())]


def _zip_xml_text(path, member):
    """Text of a docx/odt with the standard library only (no external tool).

    The file is untrusted, so: size-capped (zip bomb) and any DTD or entity declaration is
    refused before parsing. That is the only route to XXE or billion-laughs with the stdlib
    parser, and real office documents never contain one."""
    import zipfile
    from xml.etree import ElementTree as ET  # safe: DTD/ENTITY refused below, size capped
    try:
        with zipfile.ZipFile(path) as z:
            if z.getinfo(member).file_size > 50 * 1024 * 1024:
                return None
            raw = z.read(member)
    except (OSError, KeyError, zipfile.BadZipFile):
        return None
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        return None
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return None
    lines = []
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] not in ("p", "h"):   # docx w:p, odf text:p / text:h
            continue
        if el.tag.startswith("{urn:oasis:"):
            lines.append("".join(el.itertext()))
        else:
            lines.append("".join(
                n.text if n.tag.endswith("}t") and n.text else "\t" if n.tag.endswith("}tab") else ""
                for n in el.iter()))
    return "\n".join(l for l in lines if l.strip())


def doc_text(path):
    """Plain text of a pdf/docx/odt/... Never cached on disk. docx and odt need no external tool,
    pdf needs pdftotext (poppler), doc/rtf/pages use macOS textutil when it exists."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".docx", ".odt"):
        t = _zip_xml_text(path, "word/document.xml" if ext == ".docx" else "content.xml")
        if t is not None:
            return t
    if ext == ".pdf":
        tool = shutil.which("pdftotext") or "/opt/homebrew/bin/pdftotext"
        cmd = [tool, "-q", "-enc", "UTF-8", path, "-"]
    elif os.path.exists("/usr/bin/textutil"):
        cmd = ["/usr/bin/textutil", "-convert", "txt", "-stdout", path]
    else:
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=RG_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8", "replace")


# Folders and files that are noise for an agent. Applied on top of .gitignore and <root>/.ignore.
DEFAULT_IGNORE = ["node_modules", ".git", "__pycache__", ".venv", "venv", "dist", "build", "target",
                  ".next", ".cache", "*.min.js", "*.min.css", "*.map", "*.lock", "package-lock.json"]


def rg_base(listing=False):
    a = [RG, "--no-config", "--no-require-git"]
    if not listing:
        a += ["--max-filesize", "2M"]          # size cap is for content search, never for listing
    if os.path.isfile(IGN):
        a += ["--ignore-file", IGN]
    for p in SECRET_NAMES:
        a += ["-g", "!" + p]
    if os.environ.get("AGENTREAD_NO_DEFAULT_IGNORE") != "1":
        for p in DEFAULT_IGNORE:
            a += ["-g", "!" + p]
    return a


def run(args):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=RG_TIMEOUT, errors="replace")
    except subprocess.TimeoutExpired:
        die("search timed out, narrow the directory")
    if r.returncode not in (0, 1):
        err = r.stderr.strip().splitlines()
        die(err[0] if err else f"rg exited {r.returncode}")
    return r.stdout.splitlines()


def _cwd_in_root():
    """The caller's cwd when it sits inside the project root, else None."""
    try:
        cwd = os.path.realpath(os.getcwd())
    except OSError:
        return None
    return cwd if cwd == ROOT or cwd.startswith(ROOT + os.sep) else None


def resolve(p):
    """Absolute / ~ paths as given. Relative paths: the caller's cwd first when that cwd is
    inside the project root (so `cd docs/x && agentread read f.md` works), else relative to the project root."""
    cwd = _cwd_in_root()
    if not p or p == ".":
        return cwd or ROOT
    p = os.path.expanduser(p)
    if os.path.isabs(p):
        return os.path.normpath(p)
    if cwd:
        local = os.path.normpath(os.path.join(cwd, p))
        if os.path.exists(local):
            return local
    return os.path.normpath(os.path.join(ROOT, p))


def rel(p):
    r = os.path.relpath(p, ROOT)
    return p if r.startswith("..") else r


def need_dir(p):
    d = resolve(p)
    if not os.path.isdir(d):
        die(f"not a directory: {rel(d)}")
    return d


def need_file(p):
    f = resolve(p)
    if not os.path.isfile(f):
        b = os.path.basename(f).lower()
        near = sorted((x for x in files(ROOT) if os.path.basename(x).lower() == b), key=mtime, reverse=True)[:3] if b else []
        hint = ("; did you mean: " + " | ".join(rel(x) for x in near)) if near else ""
        die(f"not a file: {rel(f)}{hint}")
    if is_secret(f):
        die(f"refused: {rel(f)} looks like a secret file")
    return f


def age(t):
    s = max(0, time.time() - t)
    return f"{int(s // 86400)}d" if s >= 86400 else f"{int(s // 3600)}h" if s >= 3600 else f"{int(s // 60)}m"


def mtime(f):
    try:
        return os.path.getmtime(f)
    except OSError:
        return 0


def ignore_patterns():
    if not os.path.isfile(IGN):
        return []
    with open(IGN) as fh:
        return [l.strip() for l in fh if l.strip() and not l.startswith("#")]


def files(base):
    """Every searchable file under base (honours .ignore, .gitignore, hidden dirs, secret list)."""
    if RG:
        return run(rg_base(listing=True) + ["--files", base])
    pats = ignore_patterns()
    out = []
    for d, dirs, fs in os.walk(base):
        dirs[:] = [x for x in dirs if not x.startswith(".") and not any(fnmatch.fnmatch(x, p.rstrip("/")) for p in pats)]
        out += [os.path.join(d, f) for f in fs
                if not is_secret(f) and not any(fnmatch.fnmatch(f, p) for p in pats if not p.endswith("/"))]
    return out


BOMS = [(b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")]


def bom_encoding(path):
    try:
        with open(path, "rb") as fh:
            head = fh.read(4)
    except OSError:
        return None
    return next((enc for b, enc in BOMS if head.startswith(b)), None)


def is_text(path):
    if bom_encoding(path):                 # UTF-16 / UTF-8-BOM text (ripgrep decodes these too)
        return True
    try:
        with open(path, "rb") as fh:
            return b"\0" not in fh.read(4096)
    except OSError:
        return False


def gist(path):
    if os.path.splitext(path)[1].lower() not in TEXT_EXT:
        return ""
    try:
        with open(path, errors="ignore") as fh:
            for _ in range(20):
                l = fh.readline()
                if not l:
                    break
                l = re.sub(r"<[^>]+>", "", l).strip().lstrip("#>-*/\"' ").strip()
                if len(l) > 3 and not l.startswith(("---", "```", "<!", "import ", "from ", "!", "{", "[", "use ")):
                    return l[:70]
    except OSError:
        pass
    return ""


def cap_list(items, fmt, empty):
    if not items:
        emit(empty)
        return 1
    for x in items[:CAP]:
        emit(fmt(x))
    if len(items) > CAP:
        emit(f"... +{len(items) - CAP} more")
    return 0


def cmd_map(d):
    base = need_dir(d)
    top, loose = {}, []
    for f in files(base):
        parts = os.path.relpath(f, base).split(os.sep)
        if len(parts) == 1:
            loose.append(f)
        else:
            c, t = top.get(parts[0], (0, 0))
            top[parts[0]] = (c + 1, max(t, mtime(f)))
    for name in sorted(top):
        c, t = top[name]
        emit(f"{name}/  {c} files, edited {age(t)} ago")
    for f in sorted(loose):
        g = gist(f)
        emit(f"{os.path.basename(f)}  {g}" if g else os.path.basename(f))
    if not top and not loose:
        emit("empty (or everything here is ignored)")
        return 1
    return 0


def text_lines(f):
    """Lines of a readable file: plain text as is, pdf/docx via extraction. Media and other binary refused
    with a message an agent can act on."""
    ext = os.path.splitext(f)[1].lower()
    if ext in DOC_EXTRACT:
        t = doc_text(f)
        if t is None:
            die(f"could not extract text from {rel(f)} (pdftotext/textutil failed)")
        if not t.strip():
            die(f"no text layer in {rel(f)} (scanned document?), run OCR first", 1)
        return t.splitlines()
    if ext in MEDIA_EXT or not is_text(f):
        kind = "image/media" if ext in MEDIA_EXT else "binary"
        die(f"{kind} file, not text: {rel(f)} ({os.path.getsize(f) // 1024} KB). "
            f"To look at an image use vision_analyze on {f}")
    with open(f, encoding=bom_encoding(f) or "utf-8", errors="ignore") as fh:
        return fh.read().splitlines()


def _py_rx(rx, flags):
    p = re.escape(rx) if "-F" in flags else rx
    if "-w" in flags:
        p = r"\b(?:" + p + r")\b"
    ci = "-i" in flags or ("-S" in flags and rx == rx.lower())
    try:
        return re.compile(p, re.I if ci else 0)
    except re.error:
        return re.compile(re.escape(rx), re.I if ci else 0)


def doc_hits(base, rx, flags):
    """[(count, file, [(lineno, text)...])] for pdf/docx under base. Live extraction, nothing written."""
    docs = [base] if os.path.isfile(base) else [f for f in files(base) if os.path.splitext(f)[1].lower() in DOC_EXTRACT]
    docs = sorted((d for d in docs if os.path.splitext(d)[1].lower() in DOC_EXTRACT and not is_secret(d)),
                  key=mtime, reverse=True)[:300]
    c, out = _py_rx(rx, flags), []
    for d in docs:
        t = doc_text(d)
        if not t:
            continue
        hits = [(i, l) for i, l in enumerate(t.splitlines(), 1) if c.search(l)]
        if hits:
            out.append((len(hits), d, hits[:2]))
    return out


TEST_RX = re.compile(r"(^|/)(tests?|spec|specs|__tests__|testing|fixtures|mocks?)/|(^|/)test_[^/]*$|_tests?\\.\\w+$|\\.(test|spec)\\.\\w+$")
IDENT_RX = re.compile(r"^[A-Za-z_$][\w$]{2,}$")
_MOD = r"(?:(?:pub|public|private|protected|internal|static|final|abstract|export|default|async|unsafe|extern|inline|override|open|sealed|data|const|readonly|declare)(?:\([^)]*\))?\s+)*"


def def_pattern(name):
    """Lines that DEFINE `name` in most languages: def/class/function/fn/func/type/interface/struct/enum/trait,
    const/let/var/val bindings, `func (recv) name`, a module-level `name = ...`, and `name(...) {` methods."""
    n = re.escape(name)
    return (r"^\s*" + _MOD + r"(?:(?:def|class|function\*?|fn|func|fun|interface|struct|enum|trait|type|object|record|module|"
            r"protocol|macro_rules!|sub|proc|defn|defmacro)\s+(?:\([^)]*\)\s*)?" + n + r"\b"
            r"|(?:const|let|var|val)\s+" + n + r"\b\s*[:=]"
            r"|" + n + r"\s*\([^)]*\)\s*(?::\s*[^={;]+)?\{)"
            r"|^" + n + r"\s*(?::[^=]+)?=[^=]")


def def_files(name, base, flags):
    """{file: [(line_no, text), ...]} for files with a definition-shaped line of `name` (first 2 lines each)."""
    if not IDENT_RX.match(name):
        return {}
    doc_ex = [x for g in DOC_GLOBS for x in ("-g", "!" + g)]
    found = {}
    for line in run(rg_base() + flags + doc_ex + ["-n", "--with-filename", "-m", "2", "-e", def_pattern(name), "--", base]):
        parts = line.split(":", 2)
        if len(parts) == 3 and parts[1].isdigit():
            found.setdefault(parts[0], []).append((parts[1], parts[2]))
    return found


def _score(f, rx, n, is_def=False, defs_exist=False):
    """Relevance, not raw match count: a term in the file name beats 100 hits in a giant log.
    Counts are damped (sqrt) so bulk-match logs cannot dominate; a doc bonus lifts notes/plans."""
    low_rx = rx.lower()
    plain = not re.search(r"[\\^$.*+?()\[\]{}|]", rx)      # only literal-looking queries get name/path bonuses
    base = os.path.basename(f).lower()
    score = min(n ** 0.5, 6.0)                           # damped match count: 1->1, 4->2, 36->6
    if is_def:
        score += 30                                       # the file that defines the name is what an agent wants first
    if TEST_RX.search(f.replace(os.sep, "/")):
        score -= 8                                        # tests demoted below source definitions, never hidden
    if os.path.splitext(f)[1].lower() in DOC_EXT:
        score += 0 if defs_exist else 4                   # docs are lifted only when nothing defines the name
    if plain:
        if low_rx in base:
            score += 8                                    # query in the file name
        if low_rx in f.lower():
            score += 3                                    # query in the folder path
    age_days = (time.time() - mtime(f)) / 86400
    score += 2 if age_days < 2 else 1 if age_days < 14 else 0
    return score


def grep_ranked(rx, base, flags):
    """All matching files, ranked by relevance (see _score). Returns (ranked, preview)."""
    ranked, preview = [], {}
    doc_ex = [x for g in DOC_GLOBS for x in ("-g", "!" + g)]      # docs are handled by doc_hits, not rg
    notes = os.environ.get("AGENTREAD_RANK") == "notes"              # a folder of notes and docs: no definition boost
    with ThreadPoolExecutor(max_workers=2) as pool:                  # the definition pass runs beside the count pass
        pending = None if notes else pool.submit(def_files, rx, base, flags)
        counts = run(rg_base() + flags + doc_ex + ["-c", "--with-filename", "-e", rx, "--", base])
        defs = {} if notes else pending.result()
    for line in counts:
        f, _, n = line.rpartition(":")
        if f and n.isdigit():
            ranked.append((_score(f, rx, int(n), f in defs, bool(defs)), int(n), mtime(f), f))
            if f in defs:
                preview[f] = defs[f]                                 # show the definition line, not just the first hits
    for n, f, hits in doc_hits(base, rx, flags):
        ranked.append((_score(f, rx, n, False, bool(defs)), n, mtime(f), f))
        preview[f] = hits
    ranked.sort(reverse=True)
    return ranked, preview


def grep_checks(rx, d, allow_dash):
    base = resolve(d)
    if rx.startswith("-") and not allow_dash:
        die(f"'{rx}' looks like a flag: put the regex first: agentread grep 'REGEX' DIR: flags: -i -w -F. "
            f"To search a literal leading dash: agentread grep -- '{rx}' DIR")
    if not os.path.exists(base):
        die(f"no such path: {rel(base)}")
    if os.path.isfile(base) and is_secret(base):
        die(f"refused: {rel(base)} looks like a secret file")
    if not RG:
        die("ripgrep not found; install it (brew install ripgrep)")
    return base


def cmd_grep(rx, d, flags, allow_dash=False):
    base = grep_checks(rx, d, allow_dash)
    ranked, preview = grep_ranked(rx, base, flags)
    if not ranked:
        emit("no hits")
        return 1
    top = ranked[:max(3, CAP // 2)]
    shown = 0
    for _, n, _, f in top:
        block = [f"{rel(f)}  ({n} hit{'s' if n > 1 else ''})"]
        if f in preview:
            block += [f"  {num}: {text.strip()[:LINE_W]}" for num, text in preview[f]]
        else:
            for l in run(rg_base() + flags + ["-n", "--no-filename", "-m", "2", "-e", rx, "--", f])[:2]:
                num, _, text = l.partition(":")
                block.append(f"  {num}: {text.strip()[:LINE_W]}")
        need = sum(len(redact(x)) + 1 for x in block)
        if shown and _out + need > OUT_BUDGET - 700:        # keep room for an honest total
            break
        for x in block:
            emit(x)
        shown += 1
    rest = ranked[shown:]
    if rest:
        names, line = [], f"... +{len(rest)} more files (total {len(ranked)}): "
        for x in rest[:5]:
            if len(line) + len(", ".join(names + [rel(x[3])])) > 600:
                break
            names.append(rel(x[3]))
        emit(line + ", ".join(names))
    return 0


def cmd_name(sub, d):
    base = need_dir(d)
    hits = sorted((f for f in files(base) if sub.lower() in os.path.basename(f).lower()), key=mtime, reverse=True)
    return cap_list(hits, lambda f: f"{rel(f)}  ({age(mtime(f))})", "no files")


OUTLINE_RX = re.compile(r"^\s*(#{1,4}\s+\S|(async\s+)?def\s|class\s|function\s|"
                        r"export\s+(default\s+)?(async\s+)?(function|class|const)\s|<h[1-3][ >])")


def cmd_outline(p):
    f = need_file(p)
    lines = text_lines(f)
    heads = [(n, l) for n, l in enumerate(lines, 1) if OUTLINE_RX.match(l)]
    for k, (n, l) in enumerate(heads):
        s = f"{n}: {re.sub(r'<[^>]+>', '', l).strip()[:LINE_W]}"
        if _out + len(redact(s)) + 1 > OUT_BUDGET - 200:
            emit(f"... +{len(heads) - k} more headings from line {n} ({len(lines)} lines); "
                 f"next: agentread read {rel(f)} {n}-{n + 79}")
            return 0
        emit(s)
    emit(f"({len(lines)} lines)" if heads else f"no headings or defs ({len(lines)} lines); use agentread read")
    return 0


def cmd_read(p, rng):
    f = need_file(p)
    try:
        a, _, b = (rng or "1-80").partition("-")
        a = max(1, int(a))
        b = int(b) if b else a + 79
    except ValueError:
        die("range must look like 40-90")
    if b < a:
        die("range end is before start")
    lines = text_lines(f)
    clipped = b - a + 1 > MAX_READ
    b = min(b, a + MAX_READ - 1)
    total = len(lines)
    stop = None
    reserve = len(f"(lines {a}-{b} of {total}, output budget reached; next: agentread read {rel(f)} {b}-{b + 80})") + 8
    for i in range(a, min(b, total) + 1):
        l = lines[i - 1]
        s = f"{i}: {l[:400]}{' [...]' if len(l) > 400 else ''}"
        if i > a and _out + len(redact(s)) + 1 > OUT_BUDGET - reserve:   # always leave room for the next: hint
            stop = i
            break
        emit(s)
    if stop:
        emit(f"(lines {a}-{stop - 1} of {total}, output budget reached; "
             f"next: agentread read {rel(f)} {stop}-{stop + 79})")
        return 0
    if a > total:
        die(f"file has only {total} lines", 1)
    if total > b:
        emit(f"(lines {a}-{b} of {total}{', capped at ' + str(MAX_READ) if clipped else ''}; "
             f"next: agentread read {rel(f)} {b + 1}-{b + 80})")
    return 0


def cmd_recent(d, days):
    base = need_dir(d)
    cut = time.time() - days * 86400
    hits = sorted((f for f in files(base) if mtime(f) > cut), key=mtime, reverse=True)
    return cap_list(hits, lambda f: f"{rel(f)}  ({age(mtime(f))})", f"nothing changed in {days}d")


def cmd_doctor():
    checks = [("root", os.path.isdir(ROOT), ROOT),
              ("ripgrep", bool(RG), RG or "not found: install ripgrep (brew/apt/cargo install ripgrep)")]
    for label, ok, info in checks:
        print(f"{'ok  ' if ok else 'FAIL'} {label}: {info}")
    print(f"{'ok  ' if os.path.isfile(IGN) else 'info'} ignore file (optional): "
          f"{IGN if os.path.isfile(IGN) else 'none, using built-in defaults + .gitignore'}")
    print(f"{'ok  ' if shutil.which('pdftotext') else 'info'} pdftotext (optional, for PDFs): "
          f"{shutil.which('pdftotext') or 'not found, PDFs are skipped'}")
    if not all(ok for _, ok, _ in checks):
        return 2
    t = time.time()
    print(f"ok   searchable files: {len(files(ROOT))} (listed in {time.time() - t:.2f}s)")
    return 0


def _grep_to_rg(argv):
    """Translate a grep command line to ripgrep. Returns (rg_args, patterns, paths, recurse)."""
    out, pats, paths, recurse, i = [], [], [], False, 0
    takes_val = {"-A", "-B", "-C", "-m", "-e", "-f", "-d", "--include", "--exclude", "--exclude-dir"}
    while i < len(argv):
        a = argv[i]
        if a == "--":
            paths += argv[i + 1:]; break
        if a in ("-r", "-R", "--recursive", "--dereference-recursive"):
            recurse = True; i += 1; continue
        if a in ("-E", "--extended-regexp", "-G", "--basic-regexp", "-U", "--binary", "--line-buffered"):
            i += 1; continue                      # rg is regex-by-default and line-buffered
        simple = {"-i": "-i", "--ignore-case": "-i", "-w": "-w", "--word-regexp": "-w",
                  "-x": "-x", "--line-regexp": "-x", "-v": "-v", "--invert-match": "-v",
                  "-o": "-o", "--only-matching": "-o", "-c": "-c", "--count": "-c",
                  "-q": "-q", "--quiet": "-q", "-n": "-n", "--line-number": "-n",
                  "-F": "-F", "--fixed-strings": "-F", "-P": "--pcre2", "--perl-regexp": "--pcre2",
                  "-a": "-a", "--text": "-a", "-b": "-b", "--byte-offset": "-b",
                  "--no-messages": "--no-messages"}
        if a in simple:
            out.append(simple[a]); i += 1; continue
        if a in ("-l", "--files-with-matches"):
            out.append("--files-with-matches"); i += 1; continue
        if a in ("-L", "--files-without-match"):
            out.append("--files-without-match"); i += 1; continue      # grep -L != rg -L
        if a in ("-H", "--with-filename"):
            out.append("--with-filename"); i += 1; continue
        if a in ("-h", "--no-filename"):
            out.append("--no-filename"); i += 1; continue              # rg -h is help
        if a in ("-s", "--no-messages"):
            out.append("--no-messages"); i += 1; continue
        if a in ("-I",):                       # rg skips binary content by default already
            i += 1; continue
        if a in ("-Z", "--null"):
            out.append("--null"); i += 1; continue
        if a in ("-z", "--null-data"):
            out.append("--null-data"); i += 1; continue
        m = re.match(r"^(-[ABCm])(\d+)$", a) or re.match(r"^(-[ABC])(\d+)$", a)
        if m:
            out += [m.group(1), m.group(2)]; i += 1; continue
        if a in ("-A", "-B", "-C", "-m"):
            out += [a, argv[i + 1]]; i += 2; continue
        if a in ("-e", "--regexp"):
            pats.append(argv[i + 1]); out += ["-e", argv[i + 1]]; i += 2; continue
        if a in ("-f", "--file"):
            out += ["-f", argv[i + 1]]; i += 2; continue
        if a.startswith("--include="):
            out += ["-g", a.split("=", 1)[1]]; i += 1; continue
        if a.startswith("--exclude="):
            out += ["-g", "!" + a.split("=", 1)[1]]; i += 1; continue
        if a.startswith("--exclude-dir="):
            out += ["-g", "!" + a.split("=", 1)[1].rstrip("/") + "/"]; i += 1; continue
        if a.startswith("--colour") or a.startswith("--color"):
            out.append("--color=never"); i += 1; continue
        if a.startswith("-") and len(a) > 2 and not a.startswith("--"):
            # bundled short flags: -rni -> -r -n -i (only flags we know)
            bundle = a[1:]
            if all(("-" + ch) in ("-i", "-w", "-x", "-v", "-o", "-c", "-q", "-n", "-F", "-l", "-L",
                                  "-H", "-h", "-s", "-a", "-b", "-E", "-P", "-r", "-R", "-I") for ch in bundle):
                argv = argv[:i] + ["-" + ch for ch in bundle] + argv[i + 1:]
                continue
        if a.startswith("-") and a not in ("-",):
            die(f"raw: unknown grep flag '{a}': run 'grep --help' or use agentread grep for the cheap mode", 2)
        if not pats:
            pats.append(a); out += ["-e", a]; i += 1; continue
        paths.append(a); i += 1
    return out, pats, paths, recurse


def _host_grep_is_gnu():
    """raw mirrors the grep installed on this machine, and GNU and BSD grep differ in small ways."""
    try:
        r = subprocess.run(["grep", "--version"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "GNU grep" in (r.stdout + r.stderr)      # macOS says "BSD grep, GNU compatible"


def _prefix_names(paths):
    """Does `grep -r` print file names for these operands? BSD grep: always. GNU grep: only when it
    walks a directory or gets several operands (a single file operand prints bare lines)."""
    if not _host_grep_is_gnu():
        return True
    if len(paths) != 1:
        return True
    return os.path.isdir(os.path.expanduser(paths[0]))


def cmd_raw(argv):
    """Grep-compatible mode: same flags, same exit codes (0 match / 1 none / 2 error), unfiltered output.
    Deviations, deliberately: secret-named files are skipped (AGENTREAD_RAW_SECRETS=1 to include them) and
    grep's "Binary file X matches" line is not printed."""
    out, pats, paths, recurse = _grep_to_rg(argv)
    if not any(o == "-e" for o in out) and "-f" not in out:
        die("raw: no pattern given: agentread raw [grep-flags] PATTERN [PATH...]", 2)
    args = [RG, "--no-config", "--no-require-git", "-uu"]   # grep -r semantics: hidden + ignored files too
    fast = os.environ.get("AGENTREAD_RAW_FAST") == "1"
    if not fast:
        args += ["--threads", "1"]                          # grep's output order; parallel order differs
    if recurse and not any(o in ("--no-filename",) for o in out) and _prefix_names(paths):
        args.append("--with-filename")
    if os.environ.get("AGENTREAD_RAW_SECRETS") != "1":
        for p in SECRET_NAMES:
            args += ["-g", "!" + p]
    real_paths = []
    run_from_root = False
    no_paths = not paths
    if no_paths and not sys.stdin.isatty():
        real_paths = ["-"]                   # grep with no file arguments reads stdin
    for p in (paths or [] if real_paths else (paths or ["."])):
        if p == "-":
            real_paths.append("-"); continue
        rp = os.path.expanduser(p)
        if not os.path.isabs(rp) and not os.path.exists(rp):
            cand = os.path.join(ROOT, rp)
            if os.path.exists(cand):
                rp = p                  # not under the caller's cwd: search from the project root instead
                run_from_root = True
        if recurse and os.path.islink(rp):
            continue                     # BSD grep -r does not follow symlinks, even as arguments
        if os.path.isdir(rp) and not recurse and not os.environ.get("AGENTREAD_RAW_DIR_OK"):
            print(f"agentread raw: {p}: Is a directory", file=sys.stderr)
            return 2
        real_paths.append(rp)
    if not real_paths:                   # everything was skipped (e.g. only symlinks under -r)
        return 1
    out2 = [a for a in out if not (a == "-o" and "-c" in out)]     # grep -c counts lines, not matches
    rwd = {"cwd": ROOT} if run_from_root else {}
    try:
        r = subprocess.run(args + out2 + (["--"] if real_paths else []) + real_paths,
                           capture_output=True, text=True, errors="replace", **rwd)
    except BrokenPipeError:
        return 0
    text = r.stdout
    if "-q" in out:                      # grep -q prints nothing at all
        return r.returncode
    gargs = []
    for i, x in enumerate(out):
        if x == "-g" and i + 1 < len(out):
            gargs += ["-g", out[i + 1]]
    mode_l = any(a in ("-l", "--files-with-matches") for a in out)
    mode_L = any(a in ("-L", "--files-without-match") for a in out)
    mode_c = "-c" in out or "--count" in out
    mode_h = any(a in ("-h", "--no-filename") for a in out)
    want_binary = not any(a in ("-a", "--text", "-I") for a in out) and not mode_L
    bin_files = []
    if want_binary:                      # grep reports matching binary files; ripgrep stays silent
        b2 = subprocess.run([RG, "--no-config", "--no-require-git", "-uu", "--threads", "1",
                             "-a", "--files-with-matches"] + gargs
                            + [a for a in out2 if a in ("-i", "-w", "-x", "-v", "-F", "--pcre2")]
                            + ["-e", out2[out2.index("-e") + 1]] + real_paths,
                            capture_output=True, text=True, errors="replace", **rwd)
        named = text
        single = len(real_paths) == 1 and os.path.isfile(real_paths[0])   # one file operand: no names in the output
        if mode_h or single:             # no filenames in the output: re-run named just to classify
            hr = subprocess.run([a for a in args if a != "--no-filename"] + ["--with-filename"]
                                + [a for a in out2 if a != "--no-filename"]
                                + (["--"] if real_paths else []) + real_paths,
                                capture_output=True, text=True, errors="replace", **rwd)
            named = hr.stdout
        already = {l.split(":", 1)[0] for l in named.splitlines() if l}
        bin_files = [f for f in b2.stdout.splitlines() if f not in already]
    if (mode_c or bin_files) and recurse:
        fl = subprocess.run([RG, "--no-config", "--no-require-git", "-uu", "--threads", "1", "--files"]
                            + gargs + real_paths, capture_output=True, text=True, errors="replace", **rwd)
        order = fl.stdout.splitlines()
    if mode_c and recurse:
        counts = {}
        for line in text.splitlines():
            f, _, n = line.rpartition(":")
            counts[f] = n
        for f in bin_files:
            counts.setdefault(f, "1")
        text = "".join(f"{f}:{counts.get(f, '0')}\n" for f in order)
    elif mode_l and bin_files and recurse:
        have = set(text.splitlines())
        text = "".join(f + "\n" for f in order if f in have or f in bin_files)
    elif bin_files and recurse:
        if mode_h:                       # rebuild with filenames to place the markers, then strip them
            hargs = [a for a in args if a != "--no-filename"] + ["--with-filename"]
            hr = subprocess.run(hargs + [a for a in out2 if a != "--no-filename"]
                                + (["--"] if real_paths else []) + real_paths,
                                capture_output=True, text=True, errors="replace", **rwd)
            text = hr.stdout
        blk = {f: [] for f in order}
        for line in text.splitlines():
            for f in order:
                if line.startswith(f + ":") or line.startswith(f + "-"):
                    blk[f].append(line); break
        res = []
        for f in order:
            res.append(f"Binary file {f} matches" if f in bin_files else None)
            res += blk[f]
        text = "".join(x + "\n" for x in res if x is not None)
        if mode_h:                       # strip the leading "<path>:" / "<path>-" the way grep -h does
            tail = []
            for line in text.splitlines():
                hit = next((f for f in order if line.startswith(f + ":") or line.startswith(f + "-")), None)
                tail.append(line[len(hit) + 1:] if hit else line)
            text = "".join(x + "\n" for x in tail)
    if bin_files and not recurse and not mode_c:
        text = "".join(f"Binary file {f} matches\n" for f in bin_files) + text
    sys.stdout.write(text)
    sys.stderr.write(r.stderr)
    return r.returncode


def cmd_keys(p, name=None):
    """Names-only view of a secret file. Answers 'is KEY set?' without ever printing a value.
    Works on any path (secrets often live outside the project root, e.g. ~/.config/app/.env)."""
    path = os.path.abspath(os.path.expanduser(p))
    if not os.path.isfile(path):
        die(f"not a file: {p}")
    try:
        raw = open(path, "rb").read(1 << 20)
    except OSError as e:
        die(f"cannot read {p}: {e.strerror}")
    text = raw.decode("utf-8", errors="replace")
    found = {}
    for line in text.splitlines():
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_.\-]*)\s*=\s*(.*)$", line)
        if m and not line.lstrip().startswith("#"):
            v = m.group(2).strip().strip("'\"")
            found[m.group(1)] = len(v)
    if not found and path.endswith(".json"):
        try:
            import json as _j
            d = _j.loads(text)
            if isinstance(d, dict):
                found = {k: (len(str(v)) if v not in (None, "", [], {}) else 0) for k, v in d.items()}
        except ValueError:
            pass
    if name:
        if name not in found:
            print(f"{name}  missing")
            return 1
        print(f"{name}  {'set' if found[name] else 'empty'}")
        return 0 if found[name] else 1
    if not found:
        print(f"{p}: secret file, {len(raw)} bytes, no KEY=VALUE names found, content withheld")
        return 0
    print(f"{p}: {len(found)} keys (values never printed)")
    for k in sorted(found):
        emit(f"  {k}  {'set' if found[k] else 'empty'}")
    return 0


def _stream_run(cmd, cwd, env=None, timeout=60, limit=200_000_000, keep=12):
    """Run a command and count its output without holding it in memory. Keeps the first `keep` lines."""
    import codecs
    import threading
    t0 = time.time()
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    state = {"timed_out": False}

    def _kill():
        state["timed_out"] = True
        proc.kill()

    timer = threading.Timer(timeout, _kill)
    timer.start()
    dec = codecs.getincrementaldecoder("utf-8")("replace")
    chars = lines = 0
    head, buf, capped = [], "", False
    try:
        while True:
            chunk = proc.stdout.read(1 << 16)
            if not chunk:
                break
            text = dec.decode(chunk)
            chars += len(text)
            lines += text.count("\n")
            if len(head) < keep:
                buf += text
                parts = buf.split("\n")
                while len(parts) > 1 and len(head) < keep:
                    head.append(parts.pop(0))
                buf = "\n".join(parts)
            if chars > limit:
                capped = True
                break
    finally:
        timer.cancel()
        proc.kill()
        proc.wait()
    return {"chars": chars, "lines": lines, "secs": time.time() - t0, "head": head,
            "timed_out": state["timed_out"], "capped": capped}


def cmd_demo(argv):
    """Run plain grep, rg and agentread on the same query, live, and show what each would send an agent."""
    cap = 30000
    rest = []
    i = 0
    while i < len(argv):
        if argv[i] == "--cap" and i + 1 < len(argv) and argv[i + 1].isdigit():
            cap = int(argv[i + 1]); i += 2
        else:
            rest.append(argv[i]); i += 1
    if not rest:
        die("usage: agentread demo QUERY [DIR] [--cap CHARS]")
    query = rest[0]
    base = os.path.realpath(os.path.expanduser(rest[1])) if len(rest) > 1 else ROOT
    if not os.path.isdir(base):
        die(f"not a directory: {rest[1] if len(rest) > 1 else base}")
    if not RG:
        die("ripgrep is not installed")
    color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    live = sys.stdout.isatty()

    def c(code, text):
        return f"\033[{code}m{text}\033[0m" if color else text

    # Safety: the plain-grep side never reads secret files or .git, so the demo cannot print a secret.
    secret_ex = [f"--exclude={p}" for p in SECRET_NAMES]
    secret_rg = [x for p in SECRET_NAMES for x in ("-g", "!" + p)]
    env = dict(os.environ, AGENTREAD_ROOT=base)
    rows = [
        ("grep -rn", ["grep", "-rnI", "--exclude-dir=.git", *secret_ex, "-e", query, "."], None),
        ("rg -n", [RG, "--no-config", "-n", *secret_rg, "-e", query, "."], None),
        ("agentread grep", [sys.executable, "-m", "agentread", "grep", query, "."], env),
    ]
    print(f"\n  {c('1', 'agentread demo')}  {c('36', repr(query))}  in {base}\n")
    results = []
    for label, cmd, e in rows:
        if live:
            sys.stdout.write(f"  running {label} ...")
            sys.stdout.flush()
        r = _stream_run(cmd, base, e)
        results.append((label, r))
        if live:
            sys.stdout.write("\r\033[K")
    biggest = max(r["chars"] for _, r in results) or 1
    width = 34
    print(f"  {'':16}{'':{width + 2}}{'chars':>12}{'tokens':>10}{'time':>8}")
    for label, r in results:
        n = max(1, round(width * r["chars"] / biggest)) if r["chars"] else 0
        bar = "█" * n + " " * (width - n)
        paint = "32" if label.startswith("agentread") else "31"
        mark = "+" if r["capped"] else ""
        note = "  (timed out)" if r["timed_out"] else ""
        print(f"  {label:<16}{c(paint, bar)}  {r['chars']:>10,}{mark}{r['chars'] / 3.8:>10,.0f}{r['secs']:>7.2f}s{note}")
    g, a = results[0][1], results[2][1]
    print()
    if not g["chars"]:
        print("  no matches. Try a word that exists in this folder.\n")
        return 1
    saved = 1 - a["chars"] / g["chars"]
    if g["chars"] < 5000:
        print(f"  {c('1', 'Small search.')} grep sent {g['chars']:,} chars, so there is little to save. "
              f"agentread matters on the big ones.")
    else:
        headline = "{:.0%} less".format(saved)
        print("  " + c("1", headline) + " than grep -rn ({:,} to {:,} chars).".format(g["chars"], a["chars"]))
        if g["chars"] > cap:
            capped = 1 - a["chars"] / cap if a["chars"] < cap else 0
            print(f"  If your agent tool cuts shell output at {cap:,} chars: {capped:.0%} less "
                  f"({cap:,} to {a['chars']:,}). Change it with --cap.")
    print(c("2", "  tokens are estimated as chars / 3.8. grep excludes .git and secret files so this demo can never print one."))
    note_g = "(first 5 of {:,} lines)".format(g["lines"])
    print("\n  " + c("1", "what grep -rn would send") + " " + c("2", note_g))
    for line in g["head"][:5]:
        print("    " + c("31", redact(line)[:112]))
    note_a = "(first 10 of {:,} lines)".format(a["lines"])
    print("\n  " + c("1", "what agentread sends") + " " + c("2", note_a))
    for line in a["head"][:10]:
        print("    " + c("32", redact(line)[:112]))
    print()
    return 0


def main():
    global CAP
    a = sys.argv[1:]
    if a and a[0] in ("raw", "g"):        # grep-compatible mode: no flag stripping, no budget
        return cmd_raw(a[1:])
    if a and a[0] == "demo":
        return cmd_demo(a[1:])
    flags = ["-S"]
    for f in ("-i", "-w", "-F"):
        if f in a:
            a.remove(f)
            flags.append(f)
    if "-i" in flags:
        flags.remove("-S")           # explicit -i beats smart-case
    if "-n" in a:
        i = a.index("-n")
        try:
            CAP = max(1, min(MAX_CAP, int(a[i + 1])))
        except (IndexError, ValueError):
            die("-n needs a number")
        del a[i:i + 2]
    if a and a[0] in ("-V", "--version", "version"):
        from agentread import __version__
        print(f"agentread {__version__}")
        return 0
    if not a or a[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    c, r = a[0], a[1:]
    allow_dash = False
    if c == "grep" and len(r) > 1 and r[0] == "--":
        r = r[1:]                       # explicit "end of flags": a pattern may start with a dash
        allow_dash = True
    arg = lambda i, d=None: r[i] if len(r) > i else d
    if c == "map":
        return cmd_map(arg(0, "."))
    if c == "grep" and r:
        return cmd_grep(r[0], arg(1, "."), flags, allow_dash)
    if c == "name" and r:
        return cmd_name(r[0], arg(1, "."))
    if c == "outline" and r:
        return cmd_outline(r[0])
    if c == "read" and r:
        return cmd_read(r[0], arg(1))
    if c == "recent":
        try:
            return cmd_recent(arg(0, "."), int(arg(1, 3)))
        except ValueError:
            die("days must be a number")
    if c == "keys" and r:
        return cmd_keys(r[0], arg(1))
    if c == "doctor":
        return cmd_doctor()
    if c == "_files":                     # test hook: raw uncapped listing, used by the accuracy oracle
        for f in files(need_dir(arg(0, "."))):
            print(rel(f))
        return 0
    if c == "_grep" and r:                # test hook: every matching file + count, same engine as grep
        for _, n, _, f in grep_ranked(r[0], grep_checks(r[0], arg(1, "."), allow_dash), flags)[0]:
            print(f"{n}\t{rel(f)}")
        return 0
    print(__doc__.strip())
    return 2


def entry():
    """Console entry point: returns main()'s exit code, handles closed pipes and Ctrl-C."""
    try:
        sys.exit(main())
    except BrokenPipeError:
        sys.exit(0)
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    entry()

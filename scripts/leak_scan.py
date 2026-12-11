#!/usr/bin/env python3
"""Fail if the repo contains anything secret-shaped or machine-specific. CI and `pytest` run it.

    python scripts/leak_scan.py [repo_root]        exit 0 = clean, 1 = findings (values never printed)

Generic rules only: secret-shaped values, email addresses, IPv4 addresses, absolute home-directory paths.

Maintainers can add words that must never appear (names, employers, private project names) WITHOUT
committing them: put one per line in a file outside the repo and point AGENTREAD_LEAKWORDS at it.
That list is deliberately not part of this repository.
"""
import os
import re
import sys

ROOT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "build", "dist"}
SKIP_FILES = {"leak_scan.py"}            # holds the patterns themselves

SECRET_SHAPES = [
    r"sk-[A-Za-z0-9_\-]{20,}", r"sk_(?:live|test)_[A-Za-z0-9]{16,}", r"gh[pousr]_[A-Za-z0-9]{30,}",
    r"github_pat_[A-Za-z0-9_]{30,}", r"xox[abprs]-[A-Za-z0-9\-]{10,}", r"AKIA[0-9A-Z]{16}",
    r"AIza[0-9A-Za-z_\-]{30,}", r"eyJ[A-Za-z0-9_\-]{15,}\.[A-Za-z0-9_\-]{15,}\.[A-Za-z0-9_\-]{10,}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
]
HOME_PATH = re.compile(r"(/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+|[A-Za-z]:\\Users\\[A-Za-z0-9._-]+)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@(?!example\.(?:com|org)|users\.noreply\.github\.com)[A-Za-z0-9.-]+\.[a-z]{2,}")
IPV4 = re.compile(r"\b(?!127\.|0\.|10\.0\.0|192\.168\.|255\.)\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")


IMAGE_EXT = {".png", ".gif", ".jpg", ".jpeg", ".webp"}


def scan_image_bytes(path, rel, words):
    """Images are scanned as raw bytes: a path, username or key can hide in metadata or rendered-in text."""
    data = open(path, "rb").read()
    hits = []
    if HOME_PATH.search(data.decode("latin-1")):
        hits.append((rel, 0, "absolute home-directory path inside an image"))
    if any(re.search(rx, data.decode("latin-1")) for rx in SECRET_SHAPES):
        hits.append((rel, 0, "secret-shaped value inside an image"))
    low = data.lower()
    # Pixel data is compressed, so a short word matches by chance (a 3-letter word did, in 600 KB). Only words of
    # 6+ letters are meaningful here; what this really catches is uncompressed metadata. Text drawn INTO the
    # pixels cannot be found by a byte scan, so review the frames by eye (docs/assets are built from demo-data.js).
    if any(w.encode() in low for w in words if len(w) >= 6):
        hits.append((rel, 0, "private word from AGENTREAD_LEAKWORDS inside an image"))
    return hits


def private_words():
    path = os.environ.get("AGENTREAD_LEAKWORDS")
    if not path:
        return []
    with open(os.path.expanduser(path), encoding="utf-8") as fh:
        return [w.strip().lower() for w in fh if w.strip() and not w.startswith("#")]


def scan():
    words = private_words()
    hits = []
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.endswith(".egg-info")]
        for f in files:
            if f in SKIP_FILES:
                continue
            p = os.path.join(base, f)
            rel = os.path.relpath(p, ROOT)
            try:
                text = open(p, encoding="utf-8").read()
            except (UnicodeDecodeError, OSError):
                if os.path.splitext(f)[1].lower() in IMAGE_EXT:
                    hits += scan_image_bytes(p, rel, words)      # metadata and embedded text can leak too
                else:
                    hits.append((rel, 0, "binary or unreadable file in repo"))
                continue
            for n, line in enumerate(text.splitlines(), 1):
                low = line.lower()
                if rel == "LICENSE" and low.startswith("copyright"):
                    continue                              # the copyright holder is published on purpose
                if os.path.basename(rel) in ("pyproject.toml", "PKG-INFO") and re.match(r"^(authors\s*=|author:)", low):
                    continue                              # the package author field, same name, published on purpose
                for w in words:
                    if w in low:
                        hits.append((rel, n, "private word from AGENTREAD_LEAKWORDS"))
                if any(re.search(rx, line) for rx in SECRET_SHAPES):
                    hits.append((rel, n, "secret-shaped value"))
                if HOME_PATH.search(line):
                    hits.append((rel, n, "absolute home-directory path"))
                if EMAIL.search(line):
                    hits.append((rel, n, "email address"))
                if IPV4.search(line):
                    hits.append((rel, n, "IPv4 address"))
    return hits


if __name__ == "__main__":
    found = scan()
    for rel, n, why in found:
        print(f"{rel}:{n}: {why}")
    mode = "generic + private word list" if os.environ.get("AGENTREAD_LEAKWORDS") else "generic rules"
    print(f"leak_scan: {'CLEAN' if not found else str(len(found)) + ' finding(s)'} ({mode})")
    sys.exit(1 if found else 0)

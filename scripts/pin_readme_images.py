#!/usr/bin/env python3
"""Stamp every docs/assets image URL in README.md with ?v=<hash of the file>.

GitHub and PyPI cache images by URL for hours. A changed image on the same URL keeps showing the old picture.
A content hash in the URL makes a changed image a new URL, so no cache has seen it. Run after make_assets/make_brand.
"""
import hashlib
import os
import re

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
README = os.path.join(ROOT, "README.md")
URL = re.compile(r"(https://raw\.githubusercontent\.com/heyytars/agentread/main/docs/assets/([\w.-]+))(\?v=[0-9a-f]+)?")


def stamp(name):
    return hashlib.sha256(open(os.path.join(ROOT, "docs", "assets", name), "rb").read()).hexdigest()[:10]


def pin(text):
    return URL.sub(lambda m: f"{m.group(1)}?v={stamp(m.group(2))}", text)


if __name__ == "__main__":
    old = open(README, encoding="utf-8").read()
    new = pin(old)
    open(README, "w", encoding="utf-8").write(new)
    print(f"pinned {len(URL.findall(new))} image URLs, {'changed' if new != old else 'already current'}")

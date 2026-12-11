"""The README's takeaway lines must be the ones the asset scripts computed from the data."""
import json
import os

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
TITLES = os.path.join(ROOT, "docs", "assets", "titles.json")
README = os.path.join(ROOT, "README.md")

pytestmark = pytest.mark.skipif(not (os.path.exists(TITLES) and os.path.exists(README)), reason="docs not in this checkout")


def test_every_title_is_in_the_readme_verbatim():
    readme = open(README, encoding="utf-8").read()
    missing = [k for k, t in json.load(open(TITLES)).items() if f"<b>{t}</b>" not in readme]
    assert not missing, f"README is out of date for: {missing}. Re-run scripts/make_brand.py and make_assets.py, then paste the lines from docs/assets/titles.json"


def test_images_do_not_carry_titles_in_their_alt_text():
    readme = open(README, encoding="utf-8").read()
    for t in json.load(open(TITLES)).values():
        assert f'alt="{t}' not in readme

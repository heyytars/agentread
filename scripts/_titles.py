"""One place for the README's takeaway lines. The asset scripts compute each sentence from the same data as its
chart and record it here; tests/test_readme_titles.py fails if the README says something else."""
import json
import os
import re

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "assets", "titles.json")


def record(key, text):
    text = re.sub(r"</?em>", "", text)
    data = json.load(open(PATH)) if os.path.exists(PATH) else {}
    data[key] = text
    json.dump(data, open(PATH, "w"), indent=1, sort_keys=True)
    open(PATH, "a").write("\n")
    return text

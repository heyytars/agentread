import os
import shutil
import subprocess
import sys
import zipfile

import pytest

HAVE_RG = shutil.which("rg") is not None
needs_rg = pytest.mark.skipif(not HAVE_RG, reason="ripgrep not installed")


def make_docx(path, paragraphs, extra=""):
    body = "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in paragraphs)
    xml = (extra + '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f"<w:body>{body}</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)


@pytest.fixture
def project(tmp_path):
    """A small synthetic project. Nothing here resembles real data."""
    root = tmp_path / "proj"
    (root / "docs").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "node_modules" / "dep").mkdir(parents=True)
    (root / ".git").mkdir()
    (root / "docs" / "plan.md").write_text("# Plan\nthe quarterly needle appears here\nsecond line\n")
    (root / "docs" / "other.md").write_text("nothing relevant\n")
    (root / "src" / "app.py").write_text("def main():\n    return 'needle'\n")
    (root / "node_modules" / "dep" / "x.js").write_text("needle in vendored code\n")
    (root / ".env").write_text("API_TOKEN=fakefakefake123456\nEMPTY_ONE=\nNAME=demo\n")
    (root / ".env.example").write_text("API_TOKEN=\n")
    (root / "docs" / "big.md").write_text("\n".join(f"filler line {i} needle" for i in range(5000)))
    make_docx(root / "docs" / "brief.docx", ["Kickoff notes", "the zebra clause is on page two"])
    return root


@pytest.fixture
def run(project):
    def _run(*args, cwd=None, env=None, stdin=None):
        e = dict(os.environ, AGENTREAD_ROOT=str(project))
        e.update(env or {})
        return subprocess.run([sys.executable, "-m", "agentread", *args], cwd=cwd or project, env=e,
                              capture_output=True, text=True, input=stdin, timeout=60)
    return _run

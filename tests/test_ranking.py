"""Ranking: the file that DEFINES a name comes first, tests and docs never outrank it, nothing is hidden."""
import pytest

from conftest import needs_rg

pytestmark = needs_rg


@pytest.fixture
def code(tmp_path):
    root = tmp_path / "repo"
    for d in ("docs", "src", "tests", "web", "lib"):
        (root / d).mkdir(parents=True)
    (root / "docs" / "guide.md").write_text("\n".join("WidgetFactory is mentioned here" for _ in range(30)))
    (root / "tests" / "test_widget.py").write_text("\n".join("make = WidgetFactory()" for _ in range(30)))
    (root / "src" / "factory.py").write_text("class WidgetFactory:\n    pass\n")
    (root / "web" / "view.ts").write_text("export function renderGadget() {}\nrenderGadget();\n")
    (root / "docs" / "gadget.md").write_text("\n".join("renderGadget is documented" for _ in range(30)))
    (root / "lib" / "main.rs").write_text("pub async fn spin_wheel() {}\n")
    (root / "docs" / "wheel.md").write_text("spin_wheel\n" * 40)
    return root


def run_in(root, *args):
    import os, subprocess, sys
    return subprocess.run([sys.executable, "-m", "agentread", *args], cwd=root, capture_output=True, text=True,
                          env=dict(os.environ, AGENTREAD_ROOT=str(root)), timeout=60).stdout


def first_file(out):
    return next(l for l in out.splitlines() if l and not l.startswith(" ")).split("  (")[0]


def test_python_definition_beats_docs_and_tests(code):
    assert first_file(run_in(code, "grep", "WidgetFactory")) == "src/factory.py"


def test_typescript_and_rust_definitions_rank_first(code):
    assert first_file(run_in(code, "grep", "renderGadget")) == "web/view.ts"
    assert first_file(run_in(code, "grep", "spin_wheel")) == "lib/main.rs"


def test_definition_line_is_the_preview(code):
    out = run_in(code, "grep", "WidgetFactory")
    assert "1: class WidgetFactory:" in out.split("\n")[1]


def test_nothing_is_hidden_by_ranking(code):
    out = run_in(code, "grep", "WidgetFactory")
    assert "guide.md" in out and "test_widget.py" in out        # demoted, still listed


def test_docs_still_win_when_nothing_defines_the_name(code):
    (code / "docs" / "notes.md").write_text("plain words quarterly roadmap\n" * 3)
    assert first_file(run_in(code, "grep", "quarterly")) == "docs/notes.md"


def test_non_identifier_queries_skip_the_definition_pass(code):
    assert first_file(run_in(code, "grep", "is mentioned")).endswith("guide.md")


def test_notes_mode_ranks_documents_above_code_definitions(code):
    """AGENTREAD_RANK=notes is for knowledge-base folders: a doc that talks about WidgetFactory beats the file defining it."""
    import os, subprocess, sys
    out = subprocess.run([sys.executable, "-m", "agentread", "grep", "WidgetFactory"], cwd=code, capture_output=True, text=True,
                         env=dict(os.environ, AGENTREAD_ROOT=str(code), AGENTREAD_RANK="notes"), timeout=60).stdout
    assert first_file(out).endswith("guide.md")
    assert first_file(run_in(code, "grep", "WidgetFactory")).endswith("factory.py")      # default is unchanged

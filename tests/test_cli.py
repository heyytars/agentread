import os

from conftest import make_docx, needs_rg

pytestmark = needs_rg


def test_grep_finds_files_and_skips_vendored(run):
    r = run("grep", "needle")
    assert r.returncode == 0
    assert "plan.md" in r.stdout and "app.py" in r.stdout
    assert "node_modules" not in r.stdout


def test_grep_no_match_exit_code(run):
    assert run("grep", "zzz_not_present_zzz").returncode == 1


def test_output_is_capped(run):
    r = run("grep", "needle", "docs")
    assert len(r.stdout) <= 8200, len(r.stdout)            # budget is 8000 bytes plus one notice line


def test_read_range_and_limit(run):
    r = run("read", "docs/plan.md", "1-2")
    assert r.returncode == 0 and "# Plan" in r.stdout and "second line" not in r.stdout


def test_secret_file_is_never_read_or_listed(run):
    assert "fakefakefake" not in run("read", ".env").stdout
    assert run("read", ".env").returncode != 0
    g = run("grep", "fakefake")
    assert "fakefakefake" not in g.stdout and ".env" not in g.stdout
    assert ".env" not in run("name", "env").stdout.replace(".env.example", "")


def test_secret_values_in_ordinary_files_are_redacted(run, project):
    fake = "gh" + "p_" + "A" * 36
    (project / "docs" / "notes.md").write_text(f"deploy with token {fake} then go home\n")
    r = run("grep", "deploy")
    assert fake not in r.stdout and "[REDACTED]" in r.stdout


def test_keys_lists_names_never_values(run):
    r = run("keys", ".env")
    assert r.returncode == 0
    assert "API_TOKEN" in r.stdout and "fakefakefake" not in r.stdout + r.stderr
    assert "EMPTY_ONE" in r.stdout


def test_keys_exit_code_per_name(run):
    assert run("keys", ".env", "API_TOKEN").returncode == 0
    assert run("keys", ".env", "EMPTY_ONE").returncode == 1
    assert run("keys", ".env", "MISSING").returncode == 1


def test_docx_is_searchable(run):
    r = run("grep", "zebra")
    assert r.returncode == 0 and "brief.docx" in r.stdout


def test_docx_with_entity_declaration_is_refused(run, project):
    bomb = '<!DOCTYPE d [<!ENTITY a "AAAAAAAAAAAAAAAAAAAA">]>'
    make_docx(project / "docs" / "evil.docx", ["&a;&a;&a;"], extra=bomb)
    r = run("grep", "AAAA")
    assert "evil.docx" not in r.stdout                      # skipped, not parsed, not crashed
    assert r.returncode in (0, 1)


def test_root_defaults_to_git_root_from_subfolder(run, project):
    r = run("grep", "needle", cwd=project / "src", env={"AGENTREAD_ROOT": ""})
    assert r.returncode == 0 and "app.py" in r.stdout


import shutil
import subprocess

import pytest

RAW_CASES = [
    ["-rn", "needle", "docs/plan.md"],
    ["-rn", "needle", "docs"],
    ["-rln", "needle", "docs"],
    ["-rl", "needle", "docs", "src"],
    ["-c", "needle", "docs/plan.md"],
    ["-rc", "needle", "docs/plan.md", "docs/other.md"],
    ["-in", "NEEDLE", "docs/plan.md"],
    ["-wn", "second", "docs/plan.md"],
    ["-Fn", "needle appears", "docs/plan.md"],
    ["-vn", "needle", "docs/plan.md"],
    ["-n", "-A1", "quarterly", "docs/plan.md"],
    ["-n", "-B1", "second", "docs/plan.md"],
    ["-on", "ne*dle", "docs/plan.md"],
    ["-hn", "needle", "docs/plan.md", "src/app.py"],
    ["-n", "needle", "docs/plan.md", "src/app.py"],
    ["-q", "needle", "docs/plan.md"],
    ["-n", "zzz_not_present", "docs/plan.md"],
]


@pytest.mark.parametrize("args", RAW_CASES, ids=lambda a: " ".join(a))
def test_raw_matches_host_grep(run, project, args):
    """`raw` mirrors the grep installed on this machine: same output, same exit code."""
    if not shutil.which("grep"):
        pytest.skip("no grep")
    mine = run("raw", *args)
    ref = subprocess.run(["grep", *args], cwd=project, capture_output=True, text=True)
    assert (mine.stdout, mine.returncode) == (ref.stdout, ref.returncode)


def test_outline_and_name(run):
    assert "Plan" in run("outline", "docs/plan.md").stdout
    assert "plan.md" in run("name", "plan").stdout


def test_doctor_runs(run):
    assert run("doctor").returncode == 0


def test_version_flag_prints_the_package_version(run):
    from agentread import __version__
    for flag in ("--version", "-V"):
        r = run(flag)
        assert r.returncode == 0 and r.stdout.strip() == f"agentread {__version__}"

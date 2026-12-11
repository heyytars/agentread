from conftest import needs_rg

pytestmark = needs_rg


def test_demo_compares_three_tools(run):
    r = run("demo", "needle", env={"NO_COLOR": "1"})
    assert r.returncode == 0, r.stderr
    for label in ("grep -rn", "rg -n", "agentread grep"):
        assert label in r.stdout
    assert "chars" in r.stdout and "tokens" in r.stdout


def test_demo_never_prints_secrets(run):
    out = run("demo", "fakefake", env={"NO_COLOR": "1"}).stdout
    assert "fakefakefake" not in out            # the .env value is never read by the grep side


def test_demo_is_honest_about_small_searches(run):
    assert "Small search" in run("demo", "second line", env={"NO_COLOR": "1"}).stdout


def test_demo_no_match_exit_code(run):
    r = run("demo", "zzz_not_present_zzz", env={"NO_COLOR": "1"})
    assert r.returncode == 1 and "no matches" in r.stdout


def test_demo_needs_a_query(run):
    assert run("demo").returncode == 2

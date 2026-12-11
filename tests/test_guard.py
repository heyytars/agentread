import pytest

from agentread import guard, cli

SECRET_BLOCKED = [
    "cat .env", "cat ~/.config/app/.env", "grep -n KEY .env", "rg API_TOKEN .env.production",
    "head -5 server.pem", "cat id_rsa", "sed -n 1,5p .env", "awk '{print}' .env", "less credentials.json",
    "grep '^.*' .env", "grep -o '.*' .env", "grep -oE '[A-Z0-9]{20,}' .env", "grep -n '^[A-Z_]*' .env",
]
SECRET_ALLOWED = [
    "grep -c KEY .env", "grep -l KEY .env", "grep -q KEY .env", "cat .env | wc -l",
    "cat .env.example", "grep -o '^[A-Z_]*' .env | sort", "agentread keys .env", "ls -la .env",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    for v in ("AGENTREAD_GUARD_DIRS", "AGENTREAD_GUARD_EXEMPT", "AGENTREAD_GUARD_LOG"):
        monkeypatch.delenv(v, raising=False)
    # A bare filename only counts when the file exists (a missing file cannot leak anything).
    for name in (".env", ".env.production", ".env.example", "server.pem", "id_rsa", "credentials.json"):
        (tmp_path / name).write_text("A=1\n")
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize("cmd", SECRET_BLOCKED)
def test_secret_reads_are_blocked(cmd):
    verdict, msg = guard.check_command(cmd, ".")
    assert verdict == "secret_block" and msg and "agentread keys" in msg


@pytest.mark.parametrize("cmd", SECRET_ALLOWED)
def test_safe_secret_forms_are_allowed(cmd):
    assert guard.check_command(cmd, ".")[1] is None


def test_bypass_never_unlocks_secrets():
    assert guard.check_command("AGENTREAD_BYPASS=1 cat .env", ".")[0] == "secret_block"


def test_secret_names_match_cli():
    assert set(guard.SECRET_NAMES) == set(cli.SECRET_NAMES)
    assert set(guard.SECRET_ALLOW) == set(cli.SECRET_ALLOW)


def test_broad_guard_is_off_by_default(tmp_path):
    assert guard.check_command(f"grep -r needle {tmp_path}", str(tmp_path))[1] is None


def test_broad_guard_blocks_inside_guarded_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTREAD_GUARD_DIRS", str(tmp_path))
    verdict, msg = guard.check_command(f"grep -rn needle {tmp_path}", str(tmp_path))
    assert verdict == "block" and "agentread grep 'needle'" in msg


def test_exempt_dir_is_never_blocked(monkeypatch, tmp_path):
    repo = tmp_path / "code"
    repo.mkdir()
    monkeypatch.setenv("AGENTREAD_GUARD_DIRS", str(tmp_path))
    monkeypatch.setenv("AGENTREAD_GUARD_EXEMPT", str(repo))
    assert guard.check_command(f"grep -rn needle {repo}", str(repo))[1] is None


def test_bounded_and_counting_pipelines_are_allowed(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTREAD_GUARD_DIRS", str(tmp_path))
    for cmd in (f"grep -rn needle {tmp_path} | head -20", f"grep -rc needle {tmp_path}", f"grep -rl needle {tmp_path}"):
        assert guard.check_command(cmd, str(tmp_path))[1] is None, cmd


def test_bypass_skips_broad_guard_only(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTREAD_GUARD_DIRS", str(tmp_path))
    assert guard.check_command(f"AGENTREAD_BYPASS=1 grep -rn x {tmp_path}", str(tmp_path))[0] == "bypass"


def test_own_commands_pass(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTREAD_GUARD_DIRS", str(tmp_path))
    assert guard.check_command(f"agentread grep needle {tmp_path}", str(tmp_path))[0] == "agentread"


@pytest.mark.parametrize("junk", ["", "   ", "\x00\x01", "grep '", "cat \"unterminated", "a | | b", "$(((("])
def test_never_raises_and_fails_open(junk):
    verdict, msg = guard.check_command(junk, "/nonexistent/dir")
    assert verdict in {"allow", "secret_block", "block", "agentread", "bypass"}


def test_log_is_off_by_default_and_redacts_when_on(monkeypatch, tmp_path):
    guard.check_command("cat .env", ".")
    assert not list(tmp_path.glob("*.log"))
    logf = tmp_path / "g.log"
    monkeypatch.setenv("AGENTREAD_GUARD_LOG", str(logf))
    fake = "gh" + "p_" + "B" * 36
    guard.check_command(f"cat .env # {fake}", ".")
    text = logf.read_text()
    assert fake not in text and "secret_block" in text

import json
import subprocess
import sys

import pytest

from agentread.hooks import claude_code


@pytest.fixture(autouse=True)
def secret_files(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("A=1\n")
    monkeypatch.chdir(tmp_path)


def test_bash_secret_read_is_blocked():
    assert claude_code.decide({"tool_name": "Bash", "tool_input": {"command": "cat .env"}, "cwd": "."})


def test_read_tool_on_secret_is_blocked_but_example_is_not():
    assert claude_code.decide({"tool_name": "Read", "tool_input": {"file_path": "/x/.env"}})
    assert claude_code.decide({"tool_name": "Read", "tool_input": {"file_path": "/x/.env.example"}}) is None


def test_other_tools_and_normal_commands_pass():
    assert claude_code.decide({"tool_name": "Edit", "tool_input": {"file_path": "/x/.env"}}) is None
    assert claude_code.decide({"tool_name": "Bash", "tool_input": {"command": "ls -la"}}) is None


def _run(event_text):
    return subprocess.run([sys.executable, "-m", "agentread.hooks.claude_code"], input=event_text,
                          capture_output=True, text=True, timeout=30)   # cwd is the tmp dir holding .env


def test_exit_code_2_blocks_with_message_on_stderr():
    r = _run(json.dumps({"tool_name": "Bash", "tool_input": {"command": "cat .env"}, "cwd": "."}))
    assert r.returncode == 2 and "agentread keys" in r.stderr and r.stdout == ""


def test_exit_code_0_allows_and_garbage_input_fails_open():
    assert _run(json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}})).returncode == 0
    assert _run("not json at all").returncode == 0
    assert _run("").returncode == 0

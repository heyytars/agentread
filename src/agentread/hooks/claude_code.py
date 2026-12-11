"""Claude Code PreToolUse hook.

Reads the hook event as JSON on stdin. Exit 0 allows the call. Exit 2 blocks it and sends the
message on stderr back to the model, which is how Claude Code's hook protocol works.

Covers the Bash tool (via the guard) and the Read tool (secret files by name). Any error
allows the call: a guard must never wedge the agent.
"""
import json
import sys

from .. import guard


def decide(event: dict):
    tool = event.get("tool_name", "")
    inp = event.get("tool_input") or {}
    if tool == "Bash":
        _, msg = guard.check_command(str(inp.get("command") or ""), str(event.get("cwd") or ""),
                                     str(event.get("session_id") or ""))
        return msg
    if tool == "Read":
        path = str(inp.get("file_path") or "")
        if path and guard.secret_file_in_path(path):
            guard.log("secret_block", "Read", path, str(event.get("cwd") or ""), str(event.get("session_id") or ""))
            return guard.SECRET_HINT.format(file=path)
    return None


def main() -> int:
    try:
        event = json.load(sys.stdin)
        msg = decide(event)
    except Exception:
        return 0
    if msg:
        print(msg, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

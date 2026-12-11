"""Hermes Agent plugin: runs the agentread guard on every terminal command.

Install: copy this folder into your Hermes plugins directory as agentread-guard and enable it. Needs
`pip install agentread` in the same Python environment as Hermes.
"""
from typing import Any, Dict, Optional

from agentread import guard


def _on_pre_tool_call(tool_name: str = "", args: Any = None, session_id: str = "", **_: Any) -> Optional[Dict[str, str]]:
    try:
        if tool_name != "terminal" or not isinstance(args, dict):
            return None
        _, msg = guard.check_command(str(args.get("command") or ""), str(args.get("workdir") or ""), session_id)
        return {"action": "block", "message": msg} if msg else None
    except Exception:
        return None


def register(ctx) -> None:
    ctx.register_hook("pre_tool_call", _on_pre_tool_call)

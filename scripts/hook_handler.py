"""Ultra-fast Antigravity lifecycle hook handler for Smart Micro-Break."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from common import (
    agent_state_path,
    append_log,
    atomic_write_json,
    ensure_daemon_running,
    hook_error_log_path,
    load_config,
    read_json,
)

MAX_TRACKED_CONVERSATIONS = 8


def _safe_read_stdin_json() -> dict[str, Any]:
    try:
        raw_bytes = sys.stdin.buffer.read()
        if not raw_bytes:
            return {}
        raw = raw_bytes.decode("utf-8", errors="replace")
        if not raw.strip():
            return {}
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _extract_command_snippet(tool_call: dict[str, Any]) -> str:
    args = tool_call.get("args")
    if not isinstance(args, dict):
        return ""
    for key in ("CommandLine", "command", "Description", "Role", "query"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip().replace("\r", " ").replace("\n", " ")[:180]
    return ""


def _prune_conversations(convs: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if len(convs) <= MAX_TRACKED_CONVERSATIONS:
        return convs
    ordered = sorted(
        convs.items(),
        key=lambda kv: float((kv[1] or {}).get("last_event_at", 0.0)),
        reverse=True,
    )
    return dict(ordered[:MAX_TRACKED_CONVERSATIONS])


def apply_hook_event(
    state: dict[str, Any],
    event: str,
    payload: dict[str, Any],
    now: float | None = None,
) -> dict[str, Any]:
    """Pure state transition for Antigravity lifecycle hook events."""
    now = now if now is not None else time.time()
    convs = state.get("conversations")
    if not isinstance(convs, dict):
        convs = {}

    conv_id = str(payload.get("conversationId") or "default")
    entry = convs.get(conv_id)
    if not isinstance(entry, dict):
        entry = {
            "conversation_id": conv_id,
            "turn_id": "",
            "phase": "idle",
            "turn_started_at": 0.0,
            "phase_started_at": now,
            "invocation_num": 0,
            "tool_count": 0,
            "current_tool": "",
            "current_command": "",
            "stopped_at": 0.0,
            "turn_duration": 0.0,
            "termination_reason": "",
            "last_user_input": "",
            "last_event": "",
            "last_event_at": now,
        }

    last_input = payload.get("lastUserInput")
    if isinstance(last_input, str) and last_input.strip():
        entry["last_user_input"] = last_input.strip().replace("\n", " ")[:120]

    if event == "SessionStart":
        entry["phase"] = "idle"
        entry["phase_started_at"] = now
        entry["current_tool"] = ""
        entry["current_command"] = ""

    elif event == "PreInvocation":
        inv_num = int(payload.get("invocationNum", 0) or 0)
        is_new_turn = (
            inv_num == 0
            or entry.get("phase") == "idle"
            or not entry.get("turn_id")
        )
        if is_new_turn:
            entry["turn_id"] = f"{conv_id}:{int(now * 1000)}"
            entry["turn_started_at"] = now
            entry["tool_count"] = 0
            entry["stopped_at"] = 0.0
            entry["turn_duration"] = 0.0
            entry["termination_reason"] = ""
        entry["invocation_num"] = inv_num
        entry["phase"] = "thinking"
        entry["phase_started_at"] = now
        entry["current_tool"] = ""
        entry["current_command"] = ""

    elif event == "PreToolUse":
        tool_call = payload.get("toolCall")
        if not isinstance(tool_call, dict):
            tool_call = {}
        tool_name = str(tool_call.get("name") or "").strip()
        cmd_snippet = _extract_command_snippet(tool_call)
        if not entry.get("turn_id") or entry.get("phase") == "idle":
            entry["turn_id"] = f"{conv_id}:{int(now * 1000)}"
            entry["turn_started_at"] = now
            entry["tool_count"] = 0
        entry["tool_count"] = int(entry.get("tool_count", 0)) + 1
        entry["current_tool"] = tool_name
        entry["current_command"] = cmd_snippet
        entry["phase_started_at"] = now
        if tool_name == "ask_question":
            entry["phase"] = "waiting_user"
        else:
            entry["phase"] = "tool_running"

    elif event == "PostToolUse":
        entry["phase"] = "thinking_next"
        entry["phase_started_at"] = now
        entry["current_tool"] = ""
        entry["current_command"] = ""

    elif event == "PostInvocation":
        # Heartbeat only; keep current phase unless idle
        pass

    elif event == "Stop":
        started = float(entry.get("turn_started_at") or 0.0)
        duration = max(0.0, now - started) if started > 0 else 0.0
        entry["phase"] = "idle"
        entry["phase_started_at"] = now
        entry["stopped_at"] = now
        entry["turn_duration"] = round(duration, 2)
        entry["termination_reason"] = str(payload.get("terminationReason") or "NO_TOOL_CALL")
        entry["current_tool"] = ""
        entry["current_command"] = ""

    entry["last_event"] = event
    entry["last_event_at"] = now
    convs[conv_id] = entry

    return {
        "updated_at": now,
        "last_conversation_id": conv_id,
        "last_event": event,
        "conversations": _prune_conversations(convs),
    }


def hook_response_for_event(event: str) -> dict[str, Any]:
    if event == "PreToolUse":
        return {"decision": "allow"}
    if event == "Stop":
        return {"decision": "allow"}
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--event", default="")
    args, _ = parser.parse_known_args()

    payload = _safe_read_stdin_json()
    event = args.event or str(payload.get("hookEventName") or "")

    try:
        cfg = load_config()
        if cfg.get("enabled", True):
            st_path = agent_state_path()
            prev = read_json(st_path, {})
            if not isinstance(prev, dict):
                prev = {}
            updated = apply_hook_event(prev, event, payload)
            atomic_write_json(st_path, updated)
            if os.environ.get("SMART_MICROBREAK_NO_SPAWN") != "1":
                ensure_daemon_running()
    except Exception as exc:
        append_log(hook_error_log_path(), f"Hook {event} error: {exc!r}")

    # Always emit strict protojson-compatible output and fail open
    sys.stdout.write(json.dumps(hook_response_for_event(event)) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

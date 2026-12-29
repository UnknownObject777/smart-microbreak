"""Universal ultra-fast lifecycle hook handler for Antigravity, Claude Code, Codex, Pi, and DSH."""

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

MAX_TRACKED_CONVERSATIONS = 16

WAIT_USER_TOOLS = {
    "ask_question",
    "askuserquestion",
    "ask_user_question",
    "ask_user",
    "request_user_input",
}

EVENT_ALIASES: dict[str, str] = {
    # Session start
    "sessionstart": "session_start",
    "session_start": "session_start",
    "session/start": "session_start",
    # Turn / thinking start
    "preinvocation": "thinking_start",
    "userpromptsubmit": "thinking_start",
    "before_agent_start": "thinking_start",
    "agent_start": "thinking_start",
    "turn/start": "thinking_start",
    "turn.start": "thinking_start",
    "user/message": "thinking_start",
    "user.message": "thinking_start",
    # Tool execution start
    "pretooluse": "tool_start",
    "tool_call": "tool_start",
    "tool_execution_start": "tool_start",
    "tool/call": "tool_start",
    # Waiting on user approval / interactive prompt
    "permissionrequest": "waiting_user",
    "tool_approval_requested": "waiting_user",
    # Tool execution end
    "posttooluse": "tool_end",
    "posttoolusefailure": "tool_end",
    "tool_result": "tool_end",
    "tool_execution_end": "tool_end",
    "tool_approval_resolved": "tool_end",
    "tool/result": "tool_end",
    # Heartbeat
    "postinvocation": "heartbeat",
    "assistant/message": "heartbeat",
    "message_end": "heartbeat",
    # Turn stop / completion
    "stop": "stop",
    "stopfailure": "stop",
    "interrupt": "stop",
    "agent_end": "stop",
    "agent_settled": "stop",
    "agent-turn-complete": "stop",
    "turn/end": "stop",
    "turn.end": "stop",
    "session/disposed": "session_end",
}


def normalize_event_name(event: str) -> str:
    key = (event or "").strip().lower()
    return EVENT_ALIASES.get(key, key)


def normalize_source_name(source: str, payload: dict[str, Any]) -> str:
    raw = (
        source
        or str(payload.get("source") or "")
        or str(payload.get("agentSource") or "")
    ).strip().lower()
    if raw in ("claude", "claudecode", "claude_code", "claude-code"):
        return "claude-code"
    if raw in ("codex", "openai-codex", "codex-cli"):
        return "codex"
    if raw in ("pi", "omp", "pi-coding-agent"):
        return "pi"
    if raw in ("dsh", "dsh-go", "deepseek-harness"):
        return "dsh"
    if raw in ("antigravity", "agy"):
        return "antigravity"
    # Auto-detect from payload keys if source flag omitted
    if "hook_event_name" in payload or "tool_name" in payload or "session_id" in payload:
        if payload.get("type") == "agent-turn-complete":
            return "codex"
        return "claude-code"
    return "antigravity"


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


def _extract_tool_info(payload: dict[str, Any]) -> tuple[str, str]:
    """Extract (tool_name, command_snippet) across Antigravity, Claude Code, Codex, Pi, and DSH."""
    tool_name = ""
    args: Any = {}

    if isinstance(payload.get("toolCall"), dict):
        tc = payload["toolCall"]
        tool_name = str(tc.get("name") or "").strip()
        args = tc.get("args") or {}
    else:
        tool_name = str(
            payload.get("tool_name")
            or payload.get("toolName")
            or payload.get("name")
            or ""
        ).strip()
        args = (
            payload.get("tool_input")
            or payload.get("toolInput")
            or payload.get("input")
            or payload.get("args")
            or payload.get("arguments")
            or {}
        )

    if isinstance(args, str):
        try:
            parsed = json.loads(args)
            if isinstance(parsed, dict):
                args = parsed
        except json.JSONDecodeError:
            return tool_name, args.strip().replace("\r", " ").replace("\n", " ")[:180]

    snippet = ""
    if isinstance(args, dict):
        for key in (
            "CommandLine",
            "command",
            "cmd",
            "code",
            "Description",
            "description",
            "Role",
            "prompt",
            "query",
            "path",
            "file_path",
        ):
            val = args.get(key)
            if isinstance(val, str) and val.strip():
                snippet = val.strip().replace("\r", " ").replace("\n", " ")[:180]
                break
    return tool_name, snippet


def _extract_session_id(source: str, payload: dict[str, Any]) -> str:
    raw_id = (
        payload.get("conversationId")
        or payload.get("session_id")
        or payload.get("sessionId")
        or payload.get("thread-id")
        or payload.get("threadId")
        or payload.get("paneKey")
        or "default"
    )
    sid = str(raw_id).strip() or "default"
    if source == "antigravity":
        return sid
    return f"{source}:{sid}"


def _extract_user_input(payload: dict[str, Any]) -> str:
    for key in ("lastUserInput", "prompt", "user_prompt", "text", "message"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip().replace("\n", " ")[:120]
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
    source: str = "",
) -> dict[str, Any]:
    """Pure multi-agent state transition for lifecycle hook events."""
    now = now if now is not None else time.time()
    convs = state.get("conversations")
    if not isinstance(convs, dict):
        convs = {}

    src = normalize_source_name(source, payload)
    norm_event = normalize_event_name(event)
    conv_id = _extract_session_id(src, payload)

    entry = convs.get(conv_id)
    if not isinstance(entry, dict):
        entry = {
            "conversation_id": conv_id,
            "source": src,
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
    else:
        entry["source"] = src

    user_input = _extract_user_input(payload)
    if user_input:
        entry["last_user_input"] = user_input

    if norm_event in ("session_start", "session_end"):
        entry["phase"] = "idle"
        entry["phase_started_at"] = now
        entry["current_tool"] = ""
        entry["current_command"] = ""

    elif norm_event == "thinking_start":
        inv_num = int(payload.get("invocationNum", 0) or 0)
        is_explicit_turn_start = event.strip().lower() in (
            "userpromptsubmit",
            "before_agent_start",
            "agent_start",
            "turn/start",
            "turn.start",
            "user/message",
            "user.message",
        )
        is_new_turn = (
            is_explicit_turn_start
            or inv_num == 0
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

    elif norm_event == "tool_start":
        tool_name, cmd_snippet = _extract_tool_info(payload)
        if not entry.get("turn_id") or entry.get("phase") == "idle":
            entry["turn_id"] = f"{conv_id}:{int(now * 1000)}"
            entry["turn_started_at"] = now
            entry["tool_count"] = 0
        entry["tool_count"] = int(entry.get("tool_count", 0)) + 1
        entry["current_tool"] = tool_name
        entry["current_command"] = cmd_snippet
        entry["phase_started_at"] = now
        if tool_name.lower() in WAIT_USER_TOOLS:
            entry["phase"] = "waiting_user"
        else:
            entry["phase"] = "tool_running"

    elif norm_event == "waiting_user":
        entry["phase"] = "waiting_user"
        entry["phase_started_at"] = now

    elif norm_event == "tool_end":
        entry["phase"] = "thinking_next"
        entry["phase_started_at"] = now
        entry["current_tool"] = ""
        entry["current_command"] = ""

    elif norm_event == "heartbeat":
        pass

    elif norm_event == "stop":
        started = float(entry.get("turn_started_at") or 0.0)
        duration = max(0.0, now - started) if started > 0 else 0.0
        entry["phase"] = "idle"
        entry["phase_started_at"] = now
        entry["stopped_at"] = now
        entry["turn_duration"] = round(duration, 2)
        term = str(
            payload.get("terminationReason")
            or payload.get("stop_reason")
            or payload.get("reason")
            or ("USER_CANCELED" if event.strip().lower() == "interrupt" else "NO_TOOL_CALL")
        )
        entry["termination_reason"] = term
        entry["current_tool"] = ""
        entry["current_command"] = ""

    entry["last_event"] = event
    entry["last_event_at"] = now
    convs[conv_id] = entry

    return {
        "updated_at": now,
        "last_conversation_id": conv_id,
        "last_source": src,
        "last_event": event,
        "conversations": _prune_conversations(convs),
    }


def hook_response_for_event(event: str, source: str = "antigravity") -> dict[str, Any]:
    src = (source or "antigravity").strip().lower()
    if src == "antigravity":
        if event == "PreToolUse":
            return {"decision": "allow"}
        if event == "Stop":
            return {"decision": "allow"}
        return {}
    # Claude Code, Codex, Pi, DSH cleanly accept empty JSON object with exit 0
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--event", default="")
    parser.add_argument("--source", default="")
    parser.add_argument("--payload", default="")
    args, _ = parser.parse_known_args()

    if args.payload:
        try:
            parsed = json.loads(args.payload)
            payload = parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            payload = {}
    else:
        payload = _safe_read_stdin_json()

    event = (
        args.event
        or str(payload.get("hookEventName") or "")
        or str(payload.get("hook_event_name") or "")
        or str(payload.get("type") or "")
    )
    source = normalize_source_name(args.source, payload)

    try:
        cfg = load_config()
        if cfg.get("enabled", True):
            st_path = agent_state_path()
            prev = read_json(st_path, {})
            if not isinstance(prev, dict):
                prev = {}
            updated = apply_hook_event(prev, event, payload, source=source)
            atomic_write_json(st_path, updated)
            if os.environ.get("SMART_MICROBREAK_NO_SPAWN") != "1":
                ensure_daemon_running()
    except Exception as exc:
        append_log(hook_error_log_path(), f"Hook {source}/{event} error: {exc!r}")

    sys.stdout.write(json.dumps(hook_response_for_event(event, source)) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

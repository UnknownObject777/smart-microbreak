"""Automated unit & integration tests for Smart Micro-Break plugin."""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
PLUGIN_ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from common import DEFAULT_CONFIG
from hook_handler import apply_hook_event, hook_response_for_event
from install_adapters import (
    install_antigravity,
    install_claude,
    install_codex,
    install_core,
    install_dsh,
    install_pi,
    merge_hooks_map,
)
from microbreak_daemon import MicroBreakEngine
from sensors import detect_meeting


class SmartMicroBreakTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_data_dir = os.environ.get("SMART_MICROBREAK_DATA_DIR")
        os.environ["SMART_MICROBREAK_DATA_DIR"] = self._tmp.name
        self.sent: list[dict] = []

        def fake_notify(cfg, **kwargs):
            self.sent.append(kwargs)
            return {"channels": ["mock"], "event_type": kwargs.get("event_type")}

        self.fake_notify = fake_notify

    def tearDown(self) -> None:
        if self._old_data_dir is None:
            os.environ.pop("SMART_MICROBREAK_DATA_DIR", None)
        else:
            os.environ["SMART_MICROBREAK_DATA_DIR"] = self._old_data_dir
        self._tmp.cleanup()

    def test_mode_a_thinking_break_rest_credit_and_recall(self) -> None:
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["agent_window"]["thinking_threshold_sec"] = 20
        cfg["agent_window"]["rest_credit_min_idle_sec"] = 15
        cfg["agent_window"]["rest_credit_bonus_sec"] = 300

        engine = MicroBreakEngine(notify_fn=self.fake_notify)
        engine.focus_seconds = 1000.0
        fg = {"app": "antigravity", "title": "Antigravity", "locked": False}
        no_meeting = {"in_meeting": False, "reason": ""}
        no_sp = {"available": False, "mode": "none"}

        t0 = 1_700_000_000.0
        astate = apply_hook_event(
            {},
            "PreInvocation",
            {"conversationId": "c1", "invocationNum": 0},
            now=t0,
        )

        # At t0+10s: below 20s threshold -> no alert
        engine.step(
            now=t0 + 10,
            dt_sec=1.0,
            cfg=cfg,
            agent_state=astate,
            idle_sec=2.0,
            fg_info=fg,
            meeting_info=no_meeting,
            screenpipe_info=no_sp,
        )
        self.assertEqual(len(self.sent), 0)

        # At t0+22s: >= 20s -> Mode A break alert fires!
        engine.step(
            now=t0 + 22,
            dt_sec=1.0,
            cfg=cfg,
            agent_state=astate,
            idle_sec=5.0,
            fg_info=fg,
            meeting_info=no_meeting,
            screenpipe_info=no_sp,
        )
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0]["event_type"], "break")

        # User steps away for 25s while AI keeps working
        engine.step(
            now=t0 + 40,
            dt_sec=1.0,
            cfg=cfg,
            agent_state=astate,
            idle_sec=25.0,
            fg_info=fg,
            meeting_info=no_meeting,
            screenpipe_info=no_sp,
        )
        # Never triggers break twice in the same turn
        self.assertEqual(len(self.sent), 1)

        # Stop event arrives at t0+45s -> Recall fires & rest bonus credited!
        astate = apply_hook_event(
            astate,
            "Stop",
            {"conversationId": "c1", "terminationReason": "NO_TOOL_CALL"},
            now=t0 + 45,
        )
        engine.step(
            now=t0 + 46,
            dt_sec=1.0,
            cfg=cfg,
            agent_state=astate,
            idle_sec=28.0,
            fg_info=fg,
            meeting_info=no_meeting,
            screenpipe_info=no_sp,
        )
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self.sent[1]["event_type"], "recall")
        # Focus seconds reduced by 300s rest credit!
        self.assertLess(engine.focus_seconds, 800.0)

        # Duplicate tick after Stop must NOT recall twice
        engine.step(
            now=t0 + 48,
            dt_sec=1.0,
            cfg=cfg,
            agent_state=astate,
            idle_sec=30.0,
            fg_info=fg,
            meeting_info=no_meeting,
            screenpipe_info=no_sp,
        )
        self.assertEqual(len(self.sent), 2)

    def test_mode_a_heavy_command_faster_threshold_and_ask_question_pause(self) -> None:
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["agent_window"]["heavy_tool_threshold_sec"] = 10
        cfg["agent_window"]["thinking_threshold_sec"] = 25

        engine = MicroBreakEngine(notify_fn=self.fake_notify)
        fg = {"app": "antigravity", "title": "Antigravity", "locked": False}
        no_meeting = {"in_meeting": False, "reason": ""}
        no_sp = {"available": False, "mode": "none"}

        t0 = 1_700_001_000.0
        # ask_question pauses AI busy state (waiting on user)
        astate = apply_hook_event(
            {},
            "PreToolUse",
            {"conversationId": "c2", "toolCall": {"name": "ask_question", "args": {}}},
            now=t0,
        )
        engine.step(
            now=t0 + 30,
            dt_sec=1.0,
            cfg=cfg,
            agent_state=astate,
            idle_sec=0.5,
            fg_info=fg,
            meeting_info=no_meeting,
            screenpipe_info=no_sp,
        )
        self.assertEqual(len(self.sent), 0)

        # Heavy pytest command triggers at 10s
        astate = apply_hook_event(
            astate,
            "PreToolUse",
            {
                "conversationId": "c2",
                "toolCall": {
                    "name": "run_command",
                    "args": {"CommandLine": "pytest -v tests/"},
                },
            },
            now=t0 + 40,
        )
        engine.step(
            now=t0 + 51,
            dt_sec=1.0,
            cfg=cfg,
            agent_state=astate,
            idle_sec=1.0,
            fg_info=fg,
            meeting_info=no_meeting,
            screenpipe_info=no_sp,
        )
        self.assertEqual(len(self.sent), 1)
        self.assertIn("pytest", self.sent[0]["body"])

    def test_mode_b_flow_protection_natural_breakpoints_and_meeting_dnd(self) -> None:
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["flow_protection"]["focus_limit_sec"] = 2700
        cfg["flow_protection"]["typing_pause_sec"] = 10

        engine = MicroBreakEngine(notify_fn=self.fake_notify)
        engine.focus_seconds = 2705.0
        fg_code = {"app": "code", "title": "main.py - VS Code", "locked": False}
        fg_browser = {"app": "msedge", "title": "GitHub - Edge", "locked": False}
        no_sp = {"available": False, "mode": "none"}
        t0 = 1_700_002_000.0

        # 1. During voice meeting -> must NOT arm or notify
        engine.step(
            now=t0,
            dt_sec=1.0,
            cfg=cfg,
            agent_state={},
            idle_sec=1.0,
            fg_info=fg_code,
            meeting_info={"in_meeting": True, "reason": "腾讯会议"},
            screenpipe_info=no_sp,
        )
        self.assertEqual(engine.flow_state, "tracking")
        self.assertEqual(len(self.sent), 0)

        # 2. Meeting ends, still actively typing -> transitions to ARMED without interrupting!
        engine.step(
            now=t0 + 5,
            dt_sec=1.0,
            cfg=cfg,
            agent_state={},
            idle_sec=0.5,
            fg_info=fg_code,
            meeting_info={"in_meeting": False, "reason": ""},
            screenpipe_info=no_sp,
        )
        self.assertEqual(engine.flow_state, "armed")
        self.assertEqual(len(self.sent), 0)

        # 3. Still typing in same app -> still holds back!
        engine.step(
            now=t0 + 20,
            dt_sec=1.0,
            cfg=cfg,
            agent_state={},
            idle_sec=2.0,
            fg_info=fg_code,
            meeting_info={"in_meeting": False, "reason": ""},
            screenpipe_info=no_sp,
        )
        self.assertEqual(engine.flow_state, "armed")
        self.assertEqual(len(self.sent), 0)

        # 4. Natural breakpoint: switches app to browser -> triggers Flow Break immediately!
        engine.step(
            now=t0 + 25,
            dt_sec=1.0,
            cfg=cfg,
            agent_state={},
            idle_sec=0.5,
            fg_info=fg_browser,
            meeting_info={"in_meeting": False, "reason": ""},
            screenpipe_info=no_sp,
        )
        self.assertEqual(engine.flow_state, "cooldown")
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0]["event_type"], "flow")
        self.assertIn("切换应用", self.sent[0]["body"])

        # 5. User steps away for 130s -> natural rest resets focus streak!
        engine.step(
            now=t0 + 160,
            dt_sec=1.0,
            cfg=cfg,
            agent_state={},
            idle_sec=130.0,
            fg_info=fg_browser,
            meeting_info={"in_meeting": False, "reason": ""},
            screenpipe_info=no_sp,
        )
        self.assertEqual(engine.focus_seconds, 0.0)
        self.assertEqual(engine.flow_state, "tracking")

    def test_meeting_detection_ignores_background_mic_utilities(self) -> None:
        scfg = DEFAULT_CONFIG["sensors"]
        fg = {"app": "msedge", "title": "Google AI Studio", "locked": False}
        # NewMax background tool should be ignored, NOT treated as a voice meeting
        res = detect_meeting(
            fg, scfg, active_mic_raw=[r"C:#Program Files#newmax#NewMax.exe"]
        )
        self.assertFalse(res["in_meeting"])
        self.assertIn("newmax", res["ignored_mic_apps"])

        # Dedicated meeting app using mic -> True
        res2 = detect_meeting(
            fg, scfg, active_mic_raw=[r"C:#Program Files#WeMeet#wemeetapp.exe"]
        )
        self.assertTrue(res2["in_meeting"])

        # Browser using mic on Google Meet -> True
        fg_meet = {"app": "msedge", "title": "Google Meet - Daily Sync", "locked": False}
        res3 = detect_meeting(
            fg_meet, scfg, active_mic_raw=[r"C:#Program Files#Edge#msedge.exe"]
        )
        self.assertTrue(res3["in_meeting"])

    def test_hook_handler_direct_utf8_and_protojson_contract(self) -> None:
        env = os.environ.copy()
        env["SMART_MICROBREAK_DATA_DIR"] = self._tmp.name
        env["SMART_MICROBREAK_NO_SPAWN"] = "1"
        cfg_file = Path(self._tmp.name) / "config.json"
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["enabled"] = True
        cfg_file.write_text(json.dumps(cfg), encoding="utf-8")

        cases = [
            ("SessionStart", {"conversationId": "direct-1"}, {}),
            (
                "PreInvocation",
                {
                    "conversationId": "direct-1",
                    "invocationNum": 0,
                    "lastUserInput": "跨平台中文测试🌿智能微休息",
                },
                {},
            ),
            (
                "PreToolUse",
                {
                    "conversationId": "direct-1",
                    "toolCall": {"name": "run_command", "args": {"CommandLine": "pytest"}},
                },
                {"decision": "allow"},
            ),
            (
                "PostToolUse",
                {"conversationId": "direct-1", "toolCall": {"name": "run_command", "args": {}}},
                {},
            ),
            (
                "Stop",
                {"conversationId": "direct-1", "terminationReason": "NO_TOOL_CALL"},
                {"decision": "allow"},
            ),
        ]
        for event, payload, expected in cases:
            self.assertEqual(hook_response_for_event(event), expected)
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "hook_handler.py"), "--event", event],
                cwd=str(PLUGIN_ROOT),
                input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                capture_output=True,
                env=env,
                timeout=8,
                check=True,
            )
            parsed = json.loads(proc.stdout.decode("utf-8").strip())
            self.assertEqual(parsed, expected, f"Event {event} mismatch")

        st = json.loads(
            (Path(self._tmp.name) / "agent_state.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            st["conversations"]["direct-1"]["last_user_input"],
            "跨平台中文测试🌿智能微休息",
        )

    @unittest.skipUnless(os.name == "nt", "Windows cmd wrapper test")
    def test_hook_wrapper_strict_protojson_contract(self) -> None:
        env = os.environ.copy()
        env["SMART_MICROBREAK_DATA_DIR"] = self._tmp.name
        env["SMART_MICROBREAK_NO_SPAWN"] = "1"
        cfg_file = Path(self._tmp.name) / "config.json"
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["enabled"] = False
        cfg_file.write_text(json.dumps(cfg), encoding="utf-8")

        cases = [
            ("SessionStart", {"conversationId": "t1"}, {}),
            ("PreInvocation", {"conversationId": "t1", "invocationNum": 0}, {}),
            (
                "PreToolUse",
                {"conversationId": "t1", "toolCall": {"name": "run_command", "args": {}}},
                {"decision": "allow"},
            ),
            (
                "PostToolUse",
                {"conversationId": "t1", "toolCall": {"name": "run_command", "args": {}}},
                {},
            ),
            (
                "Stop",
                {"conversationId": "t1", "terminationReason": "NO_TOOL_CALL"},
                {"decision": "allow"},
            ),
        ]
        for event, payload, expected in cases:
            self.assertEqual(hook_response_for_event(event), expected)
            proc = subprocess.run(
                ["cmd", "/c", "scripts\\run_hook.cmd", "--event", event],
                cwd=str(PLUGIN_ROOT),
                input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                capture_output=True,
                env=env,
                timeout=8,
                check=True,
            )
            parsed = json.loads(proc.stdout.decode("utf-8").strip())
            self.assertEqual(parsed, expected, f"Event {event} mismatch")

    @unittest.skipUnless(os.name == "nt", "Windows cmd wrapper test")
    def test_hook_wrapper_utf8_chinese_stdin_no_surrogate_error(self) -> None:
        env = os.environ.copy()
        env["SMART_MICROBREAK_DATA_DIR"] = self._tmp.name
        env["SMART_MICROBREAK_NO_SPAWN"] = "1"
        env.pop("PYTHONUTF8", None)
        env.pop("PYTHONIOENCODING", None)
        cfg_file = Path(self._tmp.name) / "config.json"
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["enabled"] = True
        cfg_file.write_text(json.dumps(cfg), encoding="utf-8")

        payload = {
            "conversationId": "zh-test-1",
            "invocationNum": 0,
            "lastUserInput": "测试中文输入🌿智能微休息与浏览器自动化",
        }
        proc = subprocess.run(
            ["cmd", "/c", "scripts\\run_hook.cmd", "--event", "PreInvocation"],
            cwd=str(PLUGIN_ROOT),
            input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            capture_output=True,
            env=env,
            timeout=8,
            check=True,
        )
        self.assertEqual(json.loads(proc.stdout.decode("utf-8").strip()), {})
        err_log = Path(self._tmp.name) / "hook_errors.log"
        self.assertFalse(err_log.exists(), "hook_errors.log should not be created")
        st = json.loads((Path(self._tmp.name) / "agent_state.json").read_text(encoding="utf-8"))
        self.assertEqual(
            st["conversations"]["zh-test-1"]["last_user_input"],
            "测试中文输入🌿智能微休息与浏览器自动化",
        )
        # Clean up isolated test daemon started for tmp data dir
        stop_flag = Path(self._tmp.name) / "daemon.stop"
        stop_flag.write_text("stop\n", encoding="utf-8")

    def test_multi_agent_event_normalization_across_claude_codex_pi_dsh(self) -> None:
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["agent_window"]["thinking_threshold_sec"] = 15
        cfg["agent_window"]["heavy_tool_threshold_sec"] = 8
        cfg["agent_window"]["break_cooldown_sec"] = 10

        engine = MicroBreakEngine(notify_fn=self.fake_notify)
        fg = {"app": "windowsterminal", "title": "Terminal", "locked": False}
        no_meeting = {"in_meeting": False, "reason": ""}
        no_sp = {"available": False, "mode": "none"}
        t0 = 1_700_010_000.0

        # 1. Claude Code: UserPromptSubmit -> PermissionRequest (pauses!) -> Bash pytest -> Stop
        st = apply_hook_event(
            {},
            "UserPromptSubmit",
            {"session_id": "cc-1", "prompt": "run tests"},
            now=t0,
            source="claude-code",
        )
        st = apply_hook_event(
            st, "PermissionRequest", {"session_id": "cc-1"}, now=t0 + 5, source="claude-code"
        )
        # While waiting on user permission, must NOT trigger break
        engine.step(
            now=t0 + 40,
            dt_sec=1.0,
            cfg=cfg,
            agent_state=st,
            idle_sec=2.0,
            fg_info=fg,
            meeting_info=no_meeting,
            screenpipe_info=no_sp,
        )
        self.assertEqual(len(self.sent), 0)

        st = apply_hook_event(
            st,
            "PreToolUse",
            {"session_id": "cc-1", "tool_name": "Bash", "tool_input": {"command": "pytest -q"}},
            now=t0 + 45,
            source="claude-code",
        )
        engine.step(
            now=t0 + 55,
            dt_sec=1.0,
            cfg=cfg,
            agent_state=st,
            idle_sec=5.0,
            fg_info=fg,
            meeting_info=no_meeting,
            screenpipe_info=no_sp,
        )
        self.assertEqual(len(self.sent), 1)
        self.assertIn("Claude Code", self.sent[0]["title"])

        st = apply_hook_event(st, "Stop", {"session_id": "cc-1"}, now=t0 + 60, source="claude-code")
        engine.step(
            now=t0 + 61,
            dt_sec=1.0,
            cfg=cfg,
            agent_state=st,
            idle_sec=12.0,
            fg_info=fg,
            meeting_info=no_meeting,
            screenpipe_info=no_sp,
        )
        self.assertEqual(len(self.sent), 2)
        self.assertIn("Claude Code", self.sent[1]["title"])
        self.assertEqual(self.sent[1]["event_type"], "recall")

        # 2. Codex, Pi, and DSH event normalization checks
        st = apply_hook_event(st, "UserPromptSubmit", {"session_id": "cx-1"}, now=t0 + 100, source="codex")
        self.assertEqual(st["conversations"]["codex:cx-1"]["phase"], "thinking")
        st = apply_hook_event(st, "agent_start", {"session_id": "pi-1"}, now=t0 + 110, source="pi")
        self.assertEqual(st["conversations"]["pi:pi-1"]["phase"], "thinking")
        st = apply_hook_event(
            st,
            "tool/call",
            {"session_id": "dsh-1", "tool_name": "ask_user_question", "tool_input": {}},
            now=t0 + 120,
            source="dsh",
        )
        self.assertEqual(st["conversations"]["dsh:dsh-1"]["phase"], "waiting_user")
        st = apply_hook_event(st, "turn/end", {"session_id": "dsh-1"}, now=t0 + 130, source="dsh")
        self.assertEqual(st["conversations"]["dsh:dsh-1"]["phase"], "idle")

        # Non-Antigravity hosts emit {} on Stop & PreToolUse
        self.assertEqual(hook_response_for_event("Stop", "claude-code"), {})
        self.assertEqual(hook_response_for_event("PreToolUse", "codex"), {})

    def test_non_destructive_installer_preserves_existing_hooks_and_uninstalls_cleanly(self) -> None:
        fake_home = Path(self._tmp.name) / "home"
        (fake_home / ".claude").mkdir(parents=True)
        # Pre-existing Orca hook must NEVER be lost
        existing_claude = {
            "theme": "dark",
            "hooks": {
                "Stop": [
                    {
                        "hooks": [
                            {"type": "command", "command": "C:/orca/claude-hook.cmd || echo {}", "timeout": 10}
                        ]
                    }
                ]
            },
        }
        (fake_home / ".claude" / "settings.json").write_text(
            json.dumps(existing_claude), encoding="utf-8"
        )

        core_scripts = install_core(PLUGIN_ROOT, fake_home)
        install_antigravity(PLUGIN_ROOT, fake_home)
        install_claude(PLUGIN_ROOT, fake_home, core_scripts)
        # Run twice to verify strict idempotency
        install_claude(PLUGIN_ROOT, fake_home, core_scripts)
        install_codex(PLUGIN_ROOT, fake_home, core_scripts)
        install_pi(PLUGIN_ROOT, fake_home)
        install_dsh(PLUGIN_ROOT, fake_home)

        after = json.loads((fake_home / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(after["theme"], "dark")
        stop_hooks = after["hooks"]["Stop"]
        self.assertEqual(len(stop_hooks), 2)  # 1 Orca + 1 Smart Micro-Break (no duplicate!)
        self.assertIn("orca", stop_hooks[0]["hooks"][0]["command"])
        self.assertIn("smart-microbreak", stop_hooks[1]["hooks"][0]["command"])

        self.assertTrue((fake_home / ".codex" / "hooks.json").exists())
        self.assertTrue((fake_home / ".codex" / "skills" / "smart-microbreak" / "agents" / "openai.yaml").exists())
        self.assertTrue((fake_home / ".pi" / "agent" / "extensions" / "smart-microbreak.ts").exists())
        self.assertTrue((fake_home / ".dsh" / "skills" / "smart-microbreak" / "SKILL.md").exists())
        self.assertTrue((fake_home / ".smart-microbreak" / "adapters" / "dsh" / "package.json").exists())

        # Uninstall Claude adapter must keep Orca hook intact
        install_claude(PLUGIN_ROOT, fake_home, core_scripts, uninstall=True)
        after_un = json.loads((fake_home / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(len(after_un["hooks"]["Stop"]), 1)
        self.assertIn("orca", after_un["hooks"]["Stop"][0]["hooks"][0]["command"])
        self.assertEqual(merge_hooks_map({}, {}, uninstall=True), {})


if __name__ == "__main__":
    unittest.main(verbosity=2)

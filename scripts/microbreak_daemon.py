"""Background state-machine daemon for Smart Micro-Break (Modes A & B)."""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import signal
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
    config_path,
    daemon_log_path,
    daemon_pid_path,
    daemon_state_path,
    daemon_stop_flag_path,
    format_duration,
    format_source_name,
    get_data_dir,
    is_in_quiet_hours,
    is_snoozed,
    load_config,
    pick_break_tip,
    read_json,
    stats_path,
    today_key,
)
from notifier import dispatch_notification, ensure_sound_assets
from sensors import (
    ScreenpipeSensor,
    detect_meeting,
    get_foreground_window,
    get_idle_seconds,
)

UNREAD_PREFIX_RE = re.compile(r"^\(\d+\+?\)\s*")
ANTIGRAVITY_APP_HINTS = (
    "antigravity",
    "electron",
    "code",
    "windsurf",
    "cursor",
    "windowsterminal",
    "wt",
    "pwsh",
    "powershell",
    "cmd",
    "wezterm",
    "alacritty",
    "claude",
    "codex",
    "dsh",
)


def _clean_title(title: str) -> str:
    return UNREAD_PREFIX_RE.sub("", (title or "").strip()).strip()


def _is_heavy_task(tool_name: str, command: str, patterns: list[str]) -> bool:
    if tool_name.lower() in (
        "run_workflow",
        "invoke_subagent",
        "agent",
        "task",
        "subagent",
    ):
        return True
    cmd_l = (command or "").lower()
    return any(str(p).lower() in cmd_l for p in patterns if p)


def _describe_agent_activity(conv: dict[str, Any]) -> str:
    phase = conv.get("phase", "")
    tool = conv.get("current_tool", "")
    tool_l = tool.lower()
    cmd = conv.get("current_command", "")
    if phase == "tool_running":
        if tool_l in ("run_command", "bash", "shell", "pwsh", "exec_command", "run_code") and cmd:
            short = cmd[:36] + ("…" if len(cmd) > 36 else "")
            return f"执行命令 `{short}`"
        if tool_l == "run_workflow":
            return "运行多智能体工作流"
        if tool_l in ("invoke_subagent", "agent", "task", "subagent"):
            return f"委派子任务（{cmd[:24]}）" if cmd else "运行子智能体"
        if tool_l in ("search_web", "websearch", "webfetch"):
            return "检索网络资料"
        return f"执行工具 {tool}"
    return "深度思考与生成"


class MicroBreakEngine:
    """Testable core state machine for Mode A (Agent Window) and Mode B (Flow Protection)."""

    def __init__(self, notify_fn=dispatch_notification) -> None:
        self.notify_fn = notify_fn
        self.focus_seconds: float = 0.0
        self.flow_state: str = "tracking"  # tracking | armed | cooldown
        self.armed_since: float = 0.0
        self.armed_app: str = ""
        self.armed_title: str = ""
        self.flow_last_notified_at: float = 0.0
        self.last_break_alert_at: float = 0.0
        self.last_ext_agent_alert_at: float = 0.0
        self.ext_agent_busy_since: float = 0.0

        self.notified_turns: dict[str, float] = {}
        self.recalled_turns: dict[str, float] = {}
        self.turn_max_idle: dict[str, float] = {}

        self.today_str: str = ""
        self.stats: dict[str, Any] = self._load_stats()
        self._last_stats_flush: float = 0.0
        self._stats_dirty: bool = False

    def _load_stats(self) -> dict[str, Any]:
        raw = read_json(stats_path(), {})
        if not isinstance(raw, dict):
            raw = {}
        if "days" not in raw or not isinstance(raw["days"], dict):
            raw["days"] = {}
        return raw

    def _ensure_day(self, day: str) -> dict[str, Any]:
        days = self.stats.setdefault("days", {})
        if day not in days or not isinstance(days[day], dict):
            days[day] = {
                "active_seconds": 0.0,
                "agent_window_breaks": 0,
                "microbreaks_credited": 0,
                "recalls_sent": 0,
                "flow_breaks": 0,
                "natural_rests": 0,
                "events": [],
            }
        return days[day]

    def _record_event(
        self, kind: str, detail: str, now: float, extra: dict[str, Any] | None = None
    ) -> None:
        day = today_key(now)
        bucket = self._ensure_day(day)
        ev: dict[str, Any] = {
            "ts": round(now, 1),
            "time": dt.datetime.fromtimestamp(now).strftime("%H:%M:%S"),
            "kind": kind,
            "detail": detail,
        }
        if extra:
            ev.update(extra)
        events = bucket.setdefault("events", [])
        events.append(ev)
        if len(events) > 120:
            del events[:-120]
        self._stats_dirty = True

    def flush_stats(self, now: float, force: bool = False) -> None:
        if not self._stats_dirty and not force:
            return
        if not force and (now - self._last_stats_flush) < 30.0:
            return
        # Retain last 30 days
        days = self.stats.get("days", {})
        if len(days) > 30:
            for old_key in sorted(days.keys())[:-30]:
                days.pop(old_key, None)
        atomic_write_json(stats_path(), self.stats)
        self._last_stats_flush = now
        self._stats_dirty = False

    def _prune_turn_maps(self, now: float) -> None:
        cutoff = now - 7200.0
        self.notified_turns = {
            k: v for k, v in self.notified_turns.items() if v >= cutoff
        }
        self.recalled_turns = {
            k: v for k, v in self.recalled_turns.items() if v >= cutoff
        }
        if len(self.turn_max_idle) > 32:
            active_keys = set(self.notified_turns.keys()) | set(
                self.recalled_turns.keys()
            )
            self.turn_max_idle = {
                k: v for k, v in self.turn_max_idle.items() if k in active_keys
            }

    def step(
        self,
        *,
        now: float,
        dt_sec: float,
        cfg: dict[str, Any],
        agent_state: dict[str, Any],
        idle_sec: float,
        fg_info: dict[str, Any],
        meeting_info: dict[str, Any],
        screenpipe_info: dict[str, Any],
    ) -> dict[str, Any]:
        """Run one deterministic tick of Modes A and B. Returns telemetry dict."""
        actions: list[dict[str, Any]] = []
        day = today_key(now)
        if self.today_str and day != self.today_str:
            self.focus_seconds = 0.0
            self.flow_state = "tracking"
        self.today_str = day

        day_bucket = self._ensure_day(day)
        enabled = bool(cfg.get("enabled", True))
        quiet = is_in_quiet_hours(cfg, dt.datetime.fromtimestamp(now))
        snoozed = is_snoozed(cfg, now)
        in_meeting = bool(meeting_info.get("in_meeting", False))
        can_notify = enabled and not quiet and not snoozed and not in_meeting

        aw_cfg = cfg.get("agent_window", {})
        fp_cfg = cfg.get("flow_protection", {})
        lang = str(cfg.get("language", "zh"))

        # ------------------------------------------------------------------
        # 1. Focus & Natural Rest Tracking (feeds Mode B & Mode A rest credit)
        # ------------------------------------------------------------------
        locked = bool(fg_info.get("locked", False))
        nat_reset_sec = float(fp_cfg.get("natural_rest_reset_sec", 120))
        active_timeout = float(fp_cfg.get("active_input_timeout_sec", 60))

        if locked or idle_sec >= nat_reset_sec:
            if self.focus_seconds >= 300.0:
                day_bucket["natural_rests"] = int(day_bucket.get("natural_rests", 0)) + 1
                self._record_event(
                    "natural_rest",
                    f"离开屏幕自然休息，清零此前 {format_duration(self.focus_seconds)} 连续专注",
                    now,
                )
            self.focus_seconds = 0.0
            self.flow_state = "tracking"
            self.armed_since = 0.0
        elif idle_sec < active_timeout and dt_sec > 0:
            self.focus_seconds += dt_sec
            day_bucket["active_seconds"] = round(
                float(day_bucket.get("active_seconds", 0.0)) + dt_sec, 1
            )
            self._stats_dirty = True

        # ------------------------------------------------------------------
        # 2. Mode A: Antigravity Thinking / Long-Tool Window + Recall Loop
        # ------------------------------------------------------------------
        convs = agent_state.get("conversations")
        if not isinstance(convs, dict):
            convs = {}

        stale_timeout = float(aw_cfg.get("stale_turn_timeout_sec", 600))
        just_stopped_ts = 0.0
        active_agent_summary = "idle"

        if aw_cfg.get("enabled", True):
            for conv_id, conv in convs.items():
                if not isinstance(conv, dict):
                    continue
                phase = str(conv.get("phase", "idle"))
                turn_id = str(conv.get("turn_id", ""))
                last_ev_at = float(conv.get("last_event_at", 0.0) or 0.0)
                turn_started = float(conv.get("turn_started_at", 0.0) or 0.0)
                phase_started = float(conv.get("phase_started_at", 0.0) or 0.0)

                if phase != "idle" and last_ev_at > 0 and (now - last_ev_at) > stale_timeout:
                    # Stale turn without Stop (e.g., IDE closed mid-turn)
                    continue

                if phase in ("thinking", "thinking_next", "tool_running") and turn_id:
                    src_label = format_source_name(str(conv.get("source") or "antigravity"))
                    active_agent_summary = f"{src_label}: {phase} ({_describe_agent_activity(conv)})"
                    self.turn_max_idle[turn_id] = max(
                        self.turn_max_idle.get(turn_id, 0.0), idle_sec
                    )

                    already_notified = turn_id in self.notified_turns
                    cooldown_ok = (now - self.last_break_alert_at) >= float(
                        aw_cfg.get("break_cooldown_sec", 600)
                    )

                    if can_notify and not already_notified and cooldown_ok:
                        phase_elapsed = max(0.0, now - phase_started)
                        turn_elapsed = max(0.0, now - turn_started) if turn_started > 0 else phase_elapsed
                        trigger_reason = ""

                        if phase == "tool_running":
                            tool_name = str(conv.get("current_tool", ""))
                            cmd_str = str(conv.get("current_command", ""))
                            heavy = _is_heavy_task(
                                tool_name,
                                cmd_str,
                                list(aw_cfg.get("heavy_command_patterns", [])),
                            )
                            thr = float(
                                aw_cfg.get("heavy_tool_threshold_sec", 10)
                                if heavy
                                else aw_cfg.get("tool_threshold_sec", 15)
                            )
                            if phase_elapsed >= thr:
                                trigger_reason = f"{src_label} 正在{_describe_agent_activity(conv)}（已运行 {int(phase_elapsed)}s）"
                        else:
                            think_thr = float(aw_cfg.get("thinking_threshold_sec", 20))
                            busy_thr = float(aw_cfg.get("turn_busy_threshold_sec", 30))
                            if phase_elapsed >= think_thr:
                                trigger_reason = f"{src_label} 正在深度思考（已持续 {int(phase_elapsed)}s）"
                            elif turn_elapsed >= busy_thr:
                                trigger_reason = f"{src_label} 连续执行多步任务（已持续 {int(turn_elapsed)}s）"

                        if trigger_reason:
                            tip_title, tip_desc = pick_break_tip(lang)
                            title = f"🌿 {src_label} 思考窗口 · 趁现在{tip_title}"
                            body = (
                                f"{trigger_reason}。{tip_desc}"
                                f" 完成后我会发提示音叫你回来验收～"
                            )
                            voice_text = (
                                f"{src_label} 正在工作，趁现在{tip_title}，活动一下肩颈吧，完成后我会叫你。"
                            )
                            res = self.notify_fn(
                                cfg,
                                event_type="break",
                                title=title,
                                body=body,
                                voice_text=voice_text,
                            )
                            self.notified_turns[turn_id] = now
                            self.last_break_alert_at = now
                            day_bucket["agent_window_breaks"] = (
                                int(day_bucket.get("agent_window_breaks", 0)) + 1
                            )
                            self._record_event(
                                "agent_window_break",
                                f"{trigger_reason} -> {tip_title}",
                                now,
                                {"source": str(conv.get("source") or "antigravity"), "channels": res.get("channels", [])},
                            )
                            actions.append({"kind": "agent_window_break", "result": res})

                elif phase == "idle" and turn_id:
                    stopped_at = float(conv.get("stopped_at", 0.0) or 0.0)
                    if stopped_at > just_stopped_ts:
                        just_stopped_ts = stopped_at
                    if (
                        stopped_at > 0
                        and (now - stopped_at) <= 60.0
                        and turn_id not in self.recalled_turns
                    ):
                        src_label = format_source_name(str(conv.get("source") or "antigravity"))
                        term_reason = str(conv.get("termination_reason", ""))
                        turn_dur = float(conv.get("turn_duration", 0.0) or 0.0)
                        was_break_notified = turn_id in self.notified_turns
                        peak_idle = max(self.turn_max_idle.get(turn_id, 0.0), idle_sec)

                        # Credit real micro-break if user actually stepped away
                        min_rest = float(aw_cfg.get("rest_credit_min_idle_sec", 20))
                        bonus_sec = float(aw_cfg.get("rest_credit_bonus_sec", 300))
                        rest_credited = False
                        if was_break_notified and peak_idle >= min_rest:
                            self.focus_seconds = max(0.0, self.focus_seconds - bonus_sec)
                            day_bucket["microbreaks_credited"] = (
                                int(day_bucket.get("microbreaks_credited", 0)) + 1
                            )
                            rest_credited = True
                            self._record_event(
                                "microbreak_credited",
                                f"{src_label} 窗口期间实际离屏休息 {int(peak_idle)}s，已抵扣 {int(bonus_sec // 60)} 分钟疲劳值",
                                now,
                            )

                        fg_app = str(fg_info.get("app", "")).lower()
                        user_away = idle_sec >= 8.0 or not any(
                            h in fg_app for h in ANTIGRAVITY_APP_HINTS
                        )
                        long_recall = float(aw_cfg.get("long_turn_recall_sec", 45))
                        should_recall = (
                            term_reason != "USER_CANCELED"
                            and (
                                was_break_notified
                                or (turn_dur >= long_recall and user_away)
                            )
                        )

                        self.recalled_turns[turn_id] = now
                        if should_recall and enabled and not quiet and not snoozed:
                            credit_note = (
                                f"（刚才已记入一次有效微休息，棒！）"
                                if rest_credited
                                else ""
                            )
                            title = f"✅ {src_label} 任务已完成 · 可以回来验收啦"
                            body = (
                                f"本轮 {src_label} 任务耗时 {format_duration(turn_dur)}，现已完成并等待你的验收。{credit_note}"
                            )
                            voice_text = f"{src_label} 任务完成了，可以回来验收结果啦。"
                            res = self.notify_fn(
                                cfg,
                                event_type="recall",
                                title=title,
                                body=body,
                                voice_text=voice_text,
                            )
                            day_bucket["recalls_sent"] = (
                                int(day_bucket.get("recalls_sent", 0)) + 1
                            )
                            self._record_event(
                                "recall",
                                f"{src_label} 任务完成召回（耗时 {format_duration(turn_dur)}）",
                                now,
                                {"source": str(conv.get("source") or "antigravity"), "channels": res.get("channels", [])},
                            )
                            actions.append({"kind": "recall", "result": res})

            # Optional: screenpipe external coding agent window (Claude Code / Codex / Ollama)
            if (
                active_agent_summary == "idle"
                and screenpipe_info.get("available")
                and screenpipe_info.get("external_agent_busy")
            ):
                if self.ext_agent_busy_since <= 0:
                    self.ext_agent_busy_since = now
                ext_elapsed = now - self.ext_agent_busy_since
                think_thr = float(aw_cfg.get("thinking_threshold_sec", 20))
                cooldown_ok = (now - self.last_break_alert_at) >= float(
                    aw_cfg.get("break_cooldown_sec", 600)
                )
                if can_notify and cooldown_ok and ext_elapsed >= think_thr:
                    hint = str(screenpipe_info.get("external_agent_hint") or "外部 AI 任务")
                    tip_title, tip_desc = pick_break_tip(lang)
                    title = f"🌿 检测到长任务（{hint[:20]}）· 趁现在{tip_title}"
                    body = f"通过 screenpipe 感知到终端/AI 长任务进行中。{tip_desc}"
                    voice_text = f"检测到长任务正在运行，趁现在{tip_title}放松一下吧。"
                    res = self.notify_fn(
                        cfg,
                        event_type="break",
                        title=title,
                        body=body,
                        voice_text=voice_text,
                    )
                    self.last_break_alert_at = now
                    self.last_ext_agent_alert_at = now
                    day_bucket["agent_window_breaks"] = (
                        int(day_bucket.get("agent_window_breaks", 0)) + 1
                    )
                    self._record_event(
                        "agent_window_break",
                        f"screenpipe 感知外部任务 ({hint}) -> {tip_title}",
                        now,
                        {"channels": res.get("channels", [])},
                    )
                    actions.append({"kind": "external_agent_break", "result": res})
            else:
                self.ext_agent_busy_since = 0.0

        # ------------------------------------------------------------------
        # 3. Mode B: Cognitive Load "Flow Protection" Anti-Sedentary
        # ------------------------------------------------------------------
        if fp_cfg.get("enabled", True) and enabled:
            focus_limit = float(fp_cfg.get("focus_limit_sec", 2700))
            typing_pause = float(fp_cfg.get("typing_pause_sec", 10))
            max_armed_wait = float(fp_cfg.get("max_armed_wait_sec", 1200))
            renotify_cd = float(fp_cfg.get("renotify_cooldown_sec", 900))
            app_switch_enabled = bool(fp_cfg.get("app_switch_trigger", True))

            cur_app = str(fg_info.get("app", ""))
            cur_title = _clean_title(str(fg_info.get("title", "")))

            if self.flow_state == "cooldown":
                if (now - self.flow_last_notified_at) >= renotify_cd:
                    self.flow_state = "tracking"

            if self.flow_state == "tracking":
                if self.focus_seconds >= focus_limit and not in_meeting:
                    self.flow_state = "armed"
                    self.armed_since = now
                    self.armed_app = cur_app
                    self.armed_title = cur_title

            elif self.flow_state == "armed":
                if not can_notify:
                    # Wait peacefully until meeting / quiet hours / snooze ends
                    pass
                else:
                    breakpoint_reason = ""
                    if idle_sec >= typing_pause:
                        breakpoint_reason = f"打字停顿 {int(idle_sec)} 秒"
                    elif app_switch_enabled and (
                        (cur_app and self.armed_app and cur_app != self.armed_app)
                        or (
                            cur_title
                            and self.armed_title
                            and cur_title != self.armed_title
                        )
                    ):
                        breakpoint_reason = "切换应用或标签页"
                    elif just_stopped_ts > self.armed_since and not actions:
                        breakpoint_reason = "AI 本轮任务刚结束"
                    elif (now - self.armed_since) >= max_armed_wait:
                        breakpoint_reason = "已连续专注超过宽限上限"

                    if breakpoint_reason:
                        mins = max(1, int(round(self.focus_seconds / 60.0)))
                        tip_title, tip_desc = pick_break_tip(lang)
                        title = f"🧘 心流自然断点 · 已专注 {mins} 分钟"
                        body = (
                            f"检测到「{breakpoint_reason}」，正是无痛休息的好时机！"
                            f"建议起身离开屏幕 2–3 分钟：{tip_title}——{tip_desc}"
                        )
                        voice_text = (
                            f"你已经连续专注 {mins} 分钟了，趁现在这个自然停顿，起来远眺并舒展一下身体吧。"
                        )
                        res = self.notify_fn(
                            cfg,
                            event_type="flow",
                            title=title,
                            body=body,
                            voice_text=voice_text,
                        )
                        self.flow_state = "cooldown"
                        self.flow_last_notified_at = now
                        day_bucket["flow_breaks"] = (
                            int(day_bucket.get("flow_breaks", 0)) + 1
                        )
                        self._record_event(
                            "flow_break",
                            f"连续专注 {mins} 分钟，自然断点（{breakpoint_reason}）触发 -> {tip_title}",
                            now,
                            {"channels": res.get("channels", [])},
                        )
                        actions.append({"kind": "flow_break", "result": res})

        self._prune_turn_maps(now)
        self.flush_stats(now, force=bool(actions))

        return {
            "updated_at": now,
            "pid": os.getpid(),
            "enabled": enabled,
            "quiet_hours_active": quiet,
            "snoozed": snoozed,
            "snooze_until": cfg.get("snooze_until", 0),
            "focus_seconds": round(self.focus_seconds, 1),
            "focus_limit_sec": float(fp_cfg.get("focus_limit_sec", 2700)),
            "flow_state": self.flow_state,
            "armed_since": self.armed_since,
            "idle_seconds": round(idle_sec, 1),
            "foreground": {
                "app": fg_info.get("app", ""),
                "title": str(fg_info.get("title", ""))[:80],
                "locked": locked,
            },
            "meeting": meeting_info,
            "screenpipe": screenpipe_info,
            "agent_summary": active_agent_summary,
            "actions_count": len(actions),
        }


def _acquire_single_instance_mutex():
    """Return mutex handle if this is the sole daemon for DATA_DIR, else None."""
    if os.name != "nt":
        return True
    import ctypes

    data_hash = hashlib.sha1(str(get_data_dir()).lower().encode("utf-8")).hexdigest()[:12]
    mutex_name = f"Local\\AntigravitySmartMicroBreak_{data_hash}"
    ERROR_ALREADY_EXISTS = 183
    handle = ctypes.windll.kernel32.CreateMutexW(None, False, mutex_name)
    if not handle:
        return None
    if ctypes.windll.kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        ctypes.windll.kernel32.CloseHandle(handle)
        return None
    return handle


def run_daemon() -> int:
    mutex = _acquire_single_instance_mutex()
    if mutex is None:
        return 0

    stop_requested = False

    def _handle_sig(_signum, _frame):
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    pid_file = daemon_pid_path()
    stop_flag = daemon_stop_flag_path()
    try:
        pid_file.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass

    append_log(daemon_log_path(), f"Daemon started (pid={os.getpid()}, data={get_data_dir()})")
    try:
        ensure_sound_assets()
    except Exception:
        pass

    engine = MicroBreakEngine()
    sp_sensor = ScreenpipeSensor()
    cfg = load_config()
    cfg_mtime = config_path().stat().st_mtime if config_path().exists() else 0.0
    agent_state = read_json(agent_state_path(), {})
    agent_mtime = (
        agent_state_path().stat().st_mtime if agent_state_path().exists() else 0.0
    )

    last_tick = time.time()
    last_state_write = 0.0

    try:
        while not stop_requested:
            if stop_flag.exists():
                try:
                    stop_flag.unlink()
                except OSError:
                    pass
                break

            now = time.time()
            dt_sec = max(0.0, min(10.0, now - last_tick))
            last_tick = now

            # Hot-reload config on file change
            try:
                cp = config_path()
                if cp.exists():
                    mt = cp.stat().st_mtime
                    if mt != cfg_mtime:
                        cfg = load_config()
                        cfg_mtime = mt
            except OSError:
                pass

            # Hot-reload agent hook state on file change
            try:
                ap = agent_state_path()
                if ap.exists():
                    amt = ap.stat().st_mtime
                    if amt != agent_mtime:
                        loaded = read_json(ap, {})
                        if isinstance(loaded, dict):
                            agent_state = loaded
                        agent_mtime = amt
            except OSError:
                pass

            try:
                idle_sec = get_idle_seconds()
                fg_info = get_foreground_window()
                sp_cfg = (cfg.get("sensors") or {}).get("screenpipe") or {}
                sp_info = sp_sensor.poll(sp_cfg)
                meeting_info = detect_meeting(
                    fg_info, cfg.get("sensors") or {}, sp_info
                )

                telemetry = engine.step(
                    now=now,
                    dt_sec=dt_sec,
                    cfg=cfg,
                    agent_state=agent_state,
                    idle_sec=idle_sec,
                    fg_info=fg_info,
                    meeting_info=meeting_info,
                    screenpipe_info=sp_info,
                )

                if telemetry["actions_count"] > 0 or (now - last_state_write) >= 2.0:
                    atomic_write_json(daemon_state_path(), telemetry)
                    last_state_write = now
            except Exception as exc:
                append_log(daemon_log_path(), f"Tick error: {exc!r}")

            time.sleep(1.0)
    finally:
        engine.flush_stats(time.time(), force=True)
        try:
            if pid_file.exists() and pid_file.read_text(encoding="utf-8").strip() == str(os.getpid()):
                pid_file.unlink()
        except OSError:
            pass
        append_log(daemon_log_path(), f"Daemon stopped (pid={os.getpid()})")
        if os.name == "nt" and isinstance(mutex, int):
            import ctypes

            ctypes.windll.kernel32.CloseHandle(mutex)
    return 0


if __name__ == "__main__":
    raise SystemExit(run_daemon())

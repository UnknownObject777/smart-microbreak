"""CLI controller for Smart Micro-Break Antigravity plugin."""

from __future__ import annotations

import argparse
import copy
import datetime as dt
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
    DEFAULT_CONFIG,
    PLUGIN_ROOT,
    agent_state_path,
    config_path,
    daemon_pid_path,
    daemon_state_path,
    daemon_stop_flag_path,
    ensure_daemon_running,
    format_duration,
    get_data_dir,
    get_running_daemon_pid,
    is_in_quiet_hours,
    is_pid_alive,
    is_snoozed,
    load_config,
    pick_break_tip,
    read_json,
    save_config,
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

# Force UTF-8 console output on Windows
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


PRESETS: dict[str, dict[str, Any]] = {
    "balanced": {
        "agent_window": {
            "thinking_threshold_sec": 20,
            "turn_busy_threshold_sec": 30,
            "tool_threshold_sec": 15,
            "heavy_tool_threshold_sec": 10,
            "break_cooldown_sec": 600,
        },
        "flow_protection": {
            "focus_limit_sec": 2700,
            "typing_pause_sec": 10,
        },
        "notifications": {
            "toast": True,
            "chime": True,
            "voice": True,
            "voice_on_recall": False,
        },
    },
    "gentle": {
        "agent_window": {
            "thinking_threshold_sec": 30,
            "turn_busy_threshold_sec": 45,
            "tool_threshold_sec": 25,
            "heavy_tool_threshold_sec": 15,
            "break_cooldown_sec": 900,
        },
        "flow_protection": {
            "focus_limit_sec": 3000,
            "typing_pause_sec": 12,
        },
        "notifications": {
            "toast": True,
            "chime": True,
            "voice": False,
            "voice_on_recall": False,
        },
    },
    "strict": {
        "agent_window": {
            "thinking_threshold_sec": 15,
            "turn_busy_threshold_sec": 20,
            "tool_threshold_sec": 10,
            "heavy_tool_threshold_sec": 8,
            "break_cooldown_sec": 300,
        },
        "flow_protection": {
            "focus_limit_sec": 1800,
            "typing_pause_sec": 8,
        },
        "notifications": {
            "toast": True,
            "chime": True,
            "voice": True,
            "voice_on_recall": True,
        },
    },
    "demo": {
        "agent_window": {
            "thinking_threshold_sec": 8,
            "turn_busy_threshold_sec": 12,
            "tool_threshold_sec": 6,
            "heavy_tool_threshold_sec": 5,
            "break_cooldown_sec": 30,
            "long_turn_recall_sec": 15,
        },
        "flow_protection": {
            "focus_limit_sec": 120,
            "typing_pause_sec": 5,
            "renotify_cooldown_sec": 60,
        },
        "notifications": {
            "toast": True,
            "chime": True,
            "voice": True,
            "voice_on_recall": False,
        },
    },
}


def _parse_value(raw: str) -> Any:
    low = raw.strip().lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low == "null" or low == "none":
        return None
    try:
        if "." in raw:
            return float(raw)
        return int(raw)
    except ValueError:
        pass
    if (raw.startswith("[") and raw.endswith("]")) or (
        raw.startswith("{") and raw.endswith("}")
    ):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass
    return raw


def _get_dotted(obj: dict[str, Any], dotted: str) -> Any:
    cur: Any = obj
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            raise KeyError(dotted)
    return cur


def _set_dotted(obj: dict[str, Any], dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    cur: Any = obj
    for part in parts[:-1]:
        if part not in cur or not isinstance(cur[part], dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = value


def _stop_daemon(wait_sec: float = 4.0) -> bool:
    pid = get_running_daemon_pid()
    if pid is None:
        return True
    stop_flag = daemon_stop_flag_path()
    stop_flag.write_text("stop\n", encoding="utf-8")
    deadline = time.time() + wait_sec
    while time.time() < deadline:
        if not is_pid_alive(pid):
            return True
        time.sleep(0.15)
    # Force terminate if still alive
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(1, False, pid)
        if handle:
            ctypes.windll.kernel32.TerminateProcess(handle, 0)
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        if daemon_pid_path().exists():
            daemon_pid_path().unlink()
    except OSError:
        pass
    return True


def _progress_bar(ratio: float, width: int = 20) -> str:
    clamped = max(0.0, min(1.0, ratio))
    filled = int(round(clamped * width))
    return "█" * filled + "░" * (width - filled)


def cmd_status(args: argparse.Namespace) -> int:
    cfg = load_config()
    pid = get_running_daemon_pid()
    dstate = read_json(daemon_state_path(), {})
    astate = read_json(agent_state_path(), {})
    fg = get_foreground_window()
    idle = get_idle_seconds()
    sp = ScreenpipeSensor().poll((cfg.get("sensors") or {}).get("screenpipe") or {}, force=True)
    meeting = detect_meeting(fg, cfg.get("sensors") or {}, sp)
    now = time.time()

    focus_sec = float(dstate.get("focus_seconds", 0.0) or 0.0) if pid else 0.0
    focus_limit = float((cfg.get("flow_protection") or {}).get("focus_limit_sec", 2700))
    flow_state = str(dstate.get("flow_state", "stopped" if not pid else "tracking"))
    snooze_left = max(0.0, float(cfg.get("snooze_until", 0) or 0) - now)
    quiet = is_in_quiet_hours(cfg)

    ncfg = cfg.get("notifications", {})
    channels = []
    if ncfg.get("toast"):
        channels.append("Windows Toast")
    if ncfg.get("chime"):
        channels.append("柔音提示")
    if ncfg.get("voice"):
        channels.append("中文语音播报")
    if (ncfg.get("telegram") or {}).get("enabled"):
        channels.append("Telegram")
    if (ncfg.get("webhook") or {}).get("enabled"):
        channels.append(f"Webhook({(ncfg.get('webhook') or {}).get('kind', 'generic')})")

    payload = {
        "enabled": bool(cfg.get("enabled", True)),
        "daemon_running": pid is not None,
        "daemon_pid": pid,
        "data_dir": str(get_data_dir()),
        "focus_seconds": round(focus_sec, 1),
        "focus_limit_sec": focus_limit,
        "flow_state": flow_state,
        "idle_seconds": round(idle, 1),
        "quiet_hours_active": quiet,
        "snooze_remaining_sec": round(snooze_left, 1),
        "meeting": meeting,
        "screenpipe": sp,
        "agent_last_event": astate.get("last_event", "none"),
        "agent_last_source": astate.get("last_source", "none"),
        "agent_conversations": len(astate.get("conversations", {}) or {}),
        "agent_sources_seen": sorted(
            {
                str((c or {}).get("source", "antigravity"))
                for c in (astate.get("conversations") or {}).values()
                if isinstance(c, dict)
            }
        ),
        "channels": channels,
    }

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    status_badge = "🟢 运行中" if pid else "🟡 未启动（运行 daemon start 或下次会话自动拉起）"
    flow_labels = {
        "tracking": "专注累计中",
        "armed": "⏳ 待提醒状态（等待切应用/停顿10s自然断点）",
        "cooldown": "冷却中",
        "stopped": "未监控",
    }
    ratio = focus_sec / focus_limit if focus_limit > 0 else 0.0
    print("=== Smart Micro-Break 智能微休息 状态 ===")
    print(f"插件开关   : {'开启' if cfg.get('enabled', True) else '已禁用'}")
    print(f"监控守护   : {status_badge}" + (f" (PID {pid})" if pid else ""))
    print(
        f"连续专注   : [{_progress_bar(ratio)}] {format_duration(focus_sec)} / {format_duration(focus_limit)} ({flow_labels.get(flow_state, flow_state)})"
    )
    print(f"键鼠空闲   : {idle:.1f} 秒 | 前台窗口: {fg.get('app') or 'N/A'}")
    if snooze_left > 0:
        print(f"勿扰暂停   : 剩余 {format_duration(snooze_left)}")
    if quiet:
        qh = cfg.get("quiet_hours", {})
        print(f"夜间免打扰 : 生效中 ({qh.get('start')} - {qh.get('end')})")
    print(
        f"语音会议   : {'🔇 会议中免打扰 — ' + meeting['reason'] if meeting['in_meeting'] else '未检测到会议'}"
    )
    if meeting.get("ignored_mic_apps"):
        print(f"已忽略麦克风: {', '.join(meeting['ignored_mic_apps'])} (后台工具不误判为会议)")
    print(
        f"Screenpipe : {'🟢 已连接 (' + sp['mode'] + ')' if sp.get('available') else '⚪ 未安装/未启动（纯本地 Win32 + 多端 Agent Hooks 独立运行中）'}"
    )
    if payload["agent_sources_seen"]:
        print(
            f"活跃 Agent : {', '.join(payload['agent_sources_seen'])}（最近事件: {payload['agent_last_source']}/{payload['agent_last_event']}）"
        )
    print(f"通知通道   : {', '.join(channels) if channels else '全部关闭'}")
    print(
        f"玩法 A 阈值: 思考≥{cfg['agent_window']['thinking_threshold_sec']}s / 重型任务≥{cfg['agent_window']['heavy_tool_threshold_sec']}s / 冷却 {cfg['agent_window']['break_cooldown_sec']}s"
    )
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    stats = read_json(stats_path(), {"days": {}})
    days_map = stats.get("days", {}) if isinstance(stats, dict) else {}
    today = today_key()
    n_days = max(1, int(args.days))

    keys = sorted(days_map.keys())[-n_days:]
    if args.json:
        out = {
            "today": today,
            "days": {k: days_map[k] for k in keys},
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    print(f"=== Smart Micro-Break 专注与微休息报告（最近 {n_days} 天）===")
    if not keys:
        print("暂无统计记录。守护进程运行后会自动累计专注时长与微休息事件。")
        return 0

    for k in keys:
        b = days_map[k]
        tag = " (今日)" if k == today else ""
        print(
            f"- {k}{tag}: 专注 {format_duration(b.get('active_seconds', 0))} | "
            f"AI窗口提醒 {b.get('agent_window_breaks', 0)} 次（有效微休息 {b.get('microbreaks_credited', 0)} 次）| "
            f"完成召回 {b.get('recalls_sent', 0)} 次 | "
            f"心流断点提醒 {b.get('flow_breaks', 0)} 次 | "
            f"自然离屏休息 {b.get('natural_rests', 0)} 次"
        )

    today_bucket = days_map.get(today)
    if today_bucket and today_bucket.get("events"):
        print("\n今日最近事件：")
        for ev in today_bucket["events"][-10:]:
            print(f"  [{ev.get('time')}] ({ev.get('kind')}) {ev.get('detail')}")
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    cfg = load_config()
    tip_title, tip_desc = pick_break_tip(cfg.get("language", "zh"))
    if args.type == "break":
        title = f"🌿 AI 思考窗口 · 趁现在{tip_title}"
        body = f"Antigravity 正在深度思考（测试模拟 20s）。{tip_desc} 完成后我会发提示音叫你回来验收～"
        voice = f"AI 正在深度思考，趁现在{tip_title}，活动一下肩颈吧，完成后我会叫你。"
    elif args.type == "recall":
        title = "✅ AI 任务已完成 · 可以回来验收啦"
        body = "本轮 Antigravity 任务耗时 38 秒，现已完成并等待你的验收（测试召回闭环）。"
        voice = "AI 任务完成了，可以回来验收结果啦。"
    else:
        title = "🧘 心流自然断点 · 已专注 45 分钟"
        body = f"检测到「切换应用或打字停顿 10 秒」（测试模拟），建议起身离开屏幕 2–3 分钟：{tip_title}——{tip_desc}"
        voice = "你已经连续专注 45 分钟了，趁现在这个自然停顿，起来远眺并舒展一下身体吧。"

    override_voice = False if args.no_voice else None
    res = dispatch_notification(
        cfg,
        event_type=args.type,
        title=title,
        body=body,
        voice_text=voice,
        dry_run=args.dry_run,
        wait_local=not args.dry_run,
        override_voice=override_voice,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_daemon(args: argparse.Namespace) -> int:
    act = args.action
    if act == "start":
        started, pid = ensure_daemon_running()
        if started:
            time.sleep(0.6)
            live_pid = get_running_daemon_pid() or pid
            print(f"已启动 Smart Micro-Break 后台守护进程 (PID {live_pid})。")
        else:
            print(f"守护进程已在运行中 (PID {pid})。")
        return 0
    if act == "stop":
        _stop_daemon()
        print("已停止 Smart Micro-Break 后台守护进程。")
        return 0
    if act == "restart":
        _stop_daemon()
        time.sleep(0.2)
        started, pid = ensure_daemon_running()
        time.sleep(0.6)
        live_pid = get_running_daemon_pid() or pid
        print(f"已重启 Smart Micro-Break 后台守护进程 (PID {live_pid})。")
        return 0
    pid = get_running_daemon_pid()
    print(json.dumps({"running": pid is not None, "pid": pid}, ensure_ascii=False))
    return 0


def cmd_snooze(args: argparse.Namespace) -> int:
    cfg = load_config()
    val = str(args.duration).strip().lower()
    if val in ("off", "0", "cancel", "resume"):
        cfg["snooze_until"] = 0
        save_config(cfg)
        print("已取消勿扰暂停，恢复智能微休息提醒。")
        return 0
    mins = float(val)
    until = time.time() + max(1.0, mins) * 60.0
    cfg["snooze_until"] = round(until, 1)
    save_config(cfg)
    t_str = dt.datetime.fromtimestamp(until).strftime("%H:%M:%S")
    print(f"已暂停提醒 {int(round(mins))} 分钟（将于 {t_str} 自动恢复）。")
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    cfg = load_config()
    sub = args.config_action
    if sub == "show":
        print(json.dumps(cfg, ensure_ascii=False, indent=2))
        return 0
    if sub == "get":
        try:
            val = _get_dotted(cfg, args.key)
            print(json.dumps(val, ensure_ascii=False, indent=2))
            return 0
        except KeyError:
            print(f"未找到配置项: {args.key}", file=sys.stderr)
            return 1
    if sub == "set":
        parsed = _parse_value(args.value)
        _set_dotted(cfg, args.key, parsed)
        save_config(cfg)
        print(f"已更新 {args.key} = {json.dumps(parsed, ensure_ascii=False)}（守护进程将在 1 秒内热生效）")
        return 0
    if sub == "preset":
        preset = PRESETS.get(args.name)
        if not preset:
            print(f"未知预设: {args.name}，可选: {', '.join(PRESETS.keys())}", file=sys.stderr)
            return 1
        for section, vals in preset.items():
            if isinstance(vals, dict) and isinstance(cfg.get(section), dict):
                cfg[section].update(vals)
            else:
                cfg[section] = vals
        save_config(cfg)
        print(f"已应用预设「{args.name}」（守护进程将在 1 秒内热生效）。")
        return 0
    if sub == "reset":
        save_config(copy.deepcopy(DEFAULT_CONFIG))
        print("已恢复默认配置。")
        return 0
    return 1


def cmd_screenpipe(args: argparse.Namespace) -> int:
    cfg = load_config()
    sp_cfg = (cfg.get("sensors") or {}).get("screenpipe") or {}
    if args.sp_action == "status":
        info = ScreenpipeSensor().poll(sp_cfg, force=True)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    print(
        """=== Screenpipe 增强联动指南 ===
当前 Smart Micro-Break 无需 screenpipe 即可通过 Antigravity Hooks + Windows 原生传感完整运行玩法 A 与玩法 B。
若希望进一步获得「跨终端 OCR（识别 Claude Code / Codex / Ollama 长任务）」和「音频转写级会议免打扰」，可安装 screenpipe：

1. 安装 screenpipe（Windows PowerShell）：
   iwr get.screenpi.pe/cli.ps1 | iex
2. 启动本地服务（默认监听 http://localhost:3030 并写入 ~/.screenpipe/db.sqlite）：
   screenpipe
3. 无需重启本插件！守护进程会自动发现 localhost:3030 或 ~/.screenpipe/db.sqlite 并启用增强传感。
4. 验证连接状态：
   python scripts/microbreak_cli.py screenpipe status
"""
    )
    return 0


def cmd_doctor(_args: argparse.Namespace) -> int:
    cfg = load_config()
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"check": name, "ok": ok, "detail": detail})

    add("python", True, f"{sys.executable} ({sys.version.split()[0]})")
    agy_root = Path.home() / ".gemini" / "config" / "plugins" / "smart-microbreak"
    manifest_root = agy_root if (agy_root / "plugin.json").exists() else PLUGIN_ROOT
    add("plugin_json", (manifest_root / "plugin.json").exists(), str(manifest_root / "plugin.json"))
    add("hooks_json", (manifest_root / "hooks.json").exists(), str(manifest_root / "hooks.json"))
    add("run_hook_cmd", (Path(__file__).resolve().parent / "run_hook.cmd").exists(), "Windows hook wrapper")

    try:
        idle = get_idle_seconds()
        fg = get_foreground_window()
        add("win32_sensors", True, f"idle={idle:.1f}s, app={fg.get('app')}")
    except Exception as exc:
        add("win32_sensors", False, str(exc))

    try:
        assets = ensure_sound_assets()
        add("harmonic_chimes", all(p.exists() for p in assets.values()), f"{len(assets)} WAV files ready")
    except Exception as exc:
        add("harmonic_chimes", False, str(exc))

    pid = get_running_daemon_pid()
    add("daemon", pid is not None, f"PID {pid}" if pid else "not running (will auto-start on hook or `daemon start`)")

    sp = ScreenpipeSensor().poll((cfg.get("sensors") or {}).get("screenpipe") or {}, force=True)
    add("screenpipe_optional", True, f"connected ({sp['mode']})" if sp["available"] else "not installed (native mode active)")

    home = Path.home()
    adapters = {
        "antigravity": (home / ".gemini" / "config" / "plugins" / "smart-microbreak" / "plugin.json").exists(),
        "claude_code": (home / ".claude" / "skills" / "smart-microbreak" / "SKILL.md").exists(),
        "codex": (home / ".codex" / "hooks.json").exists()
        and "smart-microbreak" in (home / ".codex" / "hooks.json").read_text(encoding="utf-8", errors="ignore"),
        "pi": (home / ".pi" / "agent" / "extensions" / "smart-microbreak.ts").exists(),
        "dsh_skill": (home / ".dsh" / "skills" / "smart-microbreak" / "SKILL.md").exists(),
    }
    add("installed_adapters", True, ", ".join(f"{k}={'on' if v else 'off'}" for k, v in adapters.items()))

    print(json.dumps(checks, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="microbreak", description="Smart Micro-Break CLI")
    sub = p.add_subparsers(dest="command", required=True)

    p_st = sub.add_parser("status", help="查看当前实时状态")
    p_st.add_argument("--json", action="store_true")
    p_st.set_defaults(func=cmd_status)

    p_rp = sub.add_parser("report", help="查看今日与近期微休息报告")
    p_rp.add_argument("--days", type=int, default=7)
    p_rp.add_argument("--json", action="store_true")
    p_rp.set_defaults(func=cmd_report)

    p_ts = sub.add_parser("test", help="发送一次测试提醒")
    p_ts.add_argument("--type", choices=["break", "recall", "flow"], default="break")
    p_ts.add_argument("--dry-run", action="store_true")
    p_ts.add_argument("--no-voice", action="store_true")
    p_ts.set_defaults(func=cmd_test)

    p_dm = sub.add_parser("daemon", help="管理后台守护进程")
    p_dm.add_argument("action", choices=["start", "stop", "restart", "status"])
    p_dm.set_defaults(func=cmd_daemon)

    p_sn = sub.add_parser("snooze", help="临时暂停提醒（分钟数或 off）")
    p_sn.add_argument("duration")
    p_sn.set_defaults(func=cmd_snooze)

    p_cf = sub.add_parser("config", help="查看或修改配置")
    cf_sub = p_cf.add_subparsers(dest="config_action", required=True)
    cf_sub.add_parser("show")
    p_cg = cf_sub.add_parser("get")
    p_cg.add_argument("key")
    p_cs = cf_sub.add_parser("set")
    p_cs.add_argument("key")
    p_cs.add_argument("value")
    p_cp = cf_sub.add_parser("preset")
    p_cp.add_argument("name", choices=list(PRESETS.keys()))
    cf_sub.add_parser("reset")
    p_cf.set_defaults(func=cmd_config)

    p_sp = sub.add_parser("screenpipe", help="查看 screenpipe 联动状态或接入指南")
    p_sp.add_argument("sp_action", choices=["status", "guide"])
    p_sp.set_defaults(func=cmd_screenpipe)

    p_dr = sub.add_parser("doctor", help="运行环境与组件自检")
    p_dr.set_defaults(func=cmd_doctor)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

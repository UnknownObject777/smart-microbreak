"""Shared configuration, atomic persistence, process helpers, and break tips."""

from __future__ import annotations

import copy
import datetime as dt
import json
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
SHARED_HOME_DIR = Path.home() / ".smart-microbreak"
LEGACY_AGY_DATA_DIR = (
    Path.home() / ".gemini" / "config" / "plugins" / "smart-microbreak" / "data"
)

AGENT_DISPLAY_NAMES: dict[str, str] = {
    "antigravity": "Antigravity",
    "claude-code": "Claude Code",
    "codex": "Codex",
    "pi": "Pi",
    "dsh": "DSH",
}


def format_source_name(source: str) -> str:
    key = (source or "antigravity").strip().lower()
    return AGENT_DISPLAY_NAMES.get(key, source or "AI Agent")


def _migrate_legacy_data_once(target: Path) -> None:
    """One-time migration of config/stats from Antigravity-only data dir to ~/.smart-microbreak."""
    if not LEGACY_AGY_DATA_DIR.exists():
        return
    if (target / "config.json").exists() or (target / "stats.json").exists():
        return
    try:
        for fname in ("config.json", "stats.json"):
            src = LEGACY_AGY_DATA_DIR / fname
            dst = target / fname
            if src.exists() and not dst.exists():
                shutil.copy2(src, dst)
    except OSError:
        pass


def get_data_dir() -> Path:
    override = os.environ.get("SMART_MICROBREAK_DATA_DIR")
    if override:
        path = Path(override)
        path.mkdir(parents=True, exist_ok=True)
        return path
    SHARED_HOME_DIR.mkdir(parents=True, exist_ok=True)
    _migrate_legacy_data_once(SHARED_HOME_DIR)
    return SHARED_HOME_DIR


def config_path() -> Path:
    return get_data_dir() / "config.json"


def agent_state_path() -> Path:
    return get_data_dir() / "agent_state.json"


def daemon_state_path() -> Path:
    return get_data_dir() / "daemon_state.json"


def stats_path() -> Path:
    return get_data_dir() / "stats.json"


def daemon_pid_path() -> Path:
    return get_data_dir() / "daemon.pid"


def daemon_stop_flag_path() -> Path:
    return get_data_dir() / "daemon.stop"


def daemon_log_path() -> Path:
    return get_data_dir() / "daemon.log"


def hook_error_log_path() -> Path:
    return get_data_dir() / "hook_errors.log"


def sounds_dir() -> Path:
    d = get_data_dir() / "sounds"
    d.mkdir(parents=True, exist_ok=True)
    return d


DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": True,
    "language": "zh",
    "quiet_hours": {
        "enabled": False,
        "start": "23:30",
        "end": "07:30",
    },
    "snooze_until": 0,
    "agent_window": {
        "enabled": True,
        "thinking_threshold_sec": 20,
        "turn_busy_threshold_sec": 30,
        "tool_threshold_sec": 15,
        "heavy_tool_threshold_sec": 10,
        "break_cooldown_sec": 600,
        "long_turn_recall_sec": 45,
        "stale_turn_timeout_sec": 600,
        "rest_credit_min_idle_sec": 20,
        "rest_credit_bonus_sec": 300,
        "heavy_command_patterns": [
            "pytest",
            "unittest",
            "vitest",
            "jest",
            "npm run build",
            "pnpm build",
            "yarn build",
            "cargo build",
            "cargo test",
            "go test",
            "mvn ",
            "gradle",
            "docker build",
            "docker compose",
            "make ",
            "cmake",
            "ffmpeg",
            "train",
            "pip install",
            "uv sync",
            "conda ",
            "benchmark",
            "webpack",
            "tsc",
        ],
    },
    "flow_protection": {
        "enabled": True,
        "focus_limit_sec": 2700,
        "active_input_timeout_sec": 60,
        "natural_rest_reset_sec": 120,
        "typing_pause_sec": 10,
        "app_switch_trigger": True,
        "max_armed_wait_sec": 1200,
        "renotify_cooldown_sec": 900,
    },
    "sensors": {
        "meeting_dnd": True,
        "meeting_mic_apps": [
            "wemeet",
            "voovmeeting",
            "zoom",
            "teams",
            "ms-teams",
            "feishu",
            "lark",
            "dingtalk",
            "wechat",
            "weixin",
            "discord",
            "slack",
            "skype",
            "webex",
            "qq",
        ],
        "browser_apps": [
            "chrome",
            "msedge",
            "firefox",
            "brave",
            "opera",
            "arc",
            "vivaldi",
        ],
        "meeting_title_keywords": [
            "腾讯会议",
            "飞书会议",
            "钉钉会议",
            "语音通话",
            "视频通话",
            "google meet",
            "zoom meeting",
            "microsoft teams",
            "huddle",
            "webex",
            "voov",
            "call - discord",
        ],
        "ignore_mic_apps": [
            "newmax",
            "obs",
            "obs64",
            "nvidia broadcast",
            "voicemeeter",
            "audacity",
            "screenpipe",
            "wispr",
            "typeless",
        ],
        "screenpipe": {
            "enabled": True,
            "api_url": "http://localhost:3030",
            "db_path": "",
            "poll_interval_sec": 15,
            "detect_external_agents": True,
            "external_agent_keywords": [
                "claude code",
                "codex",
                "thinking...",
                "esc to interrupt",
                "compiling",
                "running tests",
                "ollama",
            ],
        },
    },
    "notifications": {
        "toast": True,
        "chime": True,
        "voice": True,
        "voice_on_recall": False,
        "voice_volume": 72,
        "voice_rate": 0,
        "telegram": {
            "enabled": False,
            "bot_token": "",
            "chat_id": "",
        },
        "webhook": {
            "enabled": False,
            "url": "",
            "kind": "generic",
        },
    },
}

BREAK_TIPS_ZH = [
    ("远眺 20 秒", "抬头望向 6 米外（20 英尺）的窗外或远处物体，放松睫状肌。"),
    ("肩颈画圈", "双肩缓慢向后绕环 5 次，下巴微收，缓解低头盯屏僵硬。"),
    ("站立伸懒腰", "起身站立 30 秒，双手举高轻拉伸脊柱并深呼吸三次。"),
    ("补水润眼", "起身喝两口温水，顺便有意识地缓慢眨眼 10 次缓解眼干。"),
    ("手腕放松", "伸直手臂轻拉手掌与手指各 10 秒，放松敲键盘的手腕。"),
    ("扩胸挺背", "双手背后相扣轻轻向后打开胸腔，把圆肩和含胸拉回来。"),
]

BREAK_TIPS_EN = [
    ("20-20-20 Eye Rest", "Look at something 20 feet away for 20 seconds to relax your eyes."),
    ("Shoulder Rolls", "Roll both shoulders backward slowly 5 times and unclench your jaw."),
    ("Stand & Stretch", "Stand up for 30 seconds, reach overhead, and take 3 deep breaths."),
    ("Hydrate & Blink", "Grab a sip of water and blink slowly 10 times to relieve eye strain."),
    ("Wrist Release", "Extend each arm and gently stretch your wrists and fingers for 10 seconds."),
]


def pick_break_tip(lang: str = "zh", seed: int | None = None) -> tuple[str, str]:
    tips = BREAK_TIPS_EN if lang == "en" else BREAK_TIPS_ZH
    rng = random.Random(seed) if seed is not None else random
    return rng.choice(tips)


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = deep_merge(result[k], v)
        else:
            result[k] = copy.deepcopy(v)
    return result


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return copy.deepcopy(default)
    for attempt in range(4):
        try:
            text = path.read_text(encoding="utf-8")
            if not text.strip():
                return copy.deepcopy(default)
            return json.loads(text)
        except (OSError, json.JSONDecodeError):
            if attempt < 3:
                time.sleep(0.02 * (attempt + 1))
    return copy.deepcopy(default)


def atomic_write_json(path: Path, data: Any) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        tmp.write_bytes(payload.encode("utf-8", errors="replace"))
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                return True
            except PermissionError:
                if attempt < 5:
                    time.sleep(0.025 * (attempt + 1))
                else:
                    raise
    except OSError:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        return False
    return False


def load_config() -> dict[str, Any]:
    p = config_path()
    if not p.exists():
        atomic_write_json(p, DEFAULT_CONFIG)
        return copy.deepcopy(DEFAULT_CONFIG)
    raw = read_json(p, {})
    if not isinstance(raw, dict):
        raw = {}
    return deep_merge(DEFAULT_CONFIG, raw)


def save_config(cfg: dict[str, Any]) -> bool:
    return atomic_write_json(config_path(), cfg)


def today_key(ts: float | None = None) -> str:
    d = dt.datetime.fromtimestamp(ts if ts is not None else time.time())
    return d.strftime("%Y-%m-%d")


def is_in_quiet_hours(cfg: dict[str, Any], now_dt: dt.datetime | None = None) -> bool:
    qh = cfg.get("quiet_hours", {})
    if not qh.get("enabled"):
        return False
    now_dt = now_dt or dt.datetime.now()
    try:
        sh, sm = (int(x) for x in str(qh.get("start", "23:30")).split(":"))
        eh, em = (int(x) for x in str(qh.get("end", "07:30")).split(":"))
    except (ValueError, TypeError):
        return False
    cur = now_dt.hour * 60 + now_dt.minute
    start_m = sh * 60 + sm
    end_m = eh * 60 + em
    if start_m == end_m:
        return False
    if start_m < end_m:
        return start_m <= cur < end_m
    return cur >= start_m or cur < end_m


def is_snoozed(cfg: dict[str, Any], now: float | None = None) -> bool:
    now = now if now is not None else time.time()
    try:
        until = float(cfg.get("snooze_until", 0) or 0)
    except (ValueError, TypeError):
        return False
    return until > now


def format_duration(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h > 0:
        return f"{h}小时{m}分"
    if m > 0:
        return f"{m}分{sec:02d}秒"
    return f"{sec}秒"


def is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        handle = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
        )
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong(0)
            ok = ctypes.windll.kernel32.GetExitCodeProcess(
                handle, ctypes.byref(exit_code)
            )
            return bool(ok and exit_code.value == STILL_ACTIVE)
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def get_running_daemon_pid() -> int | None:
    p = daemon_pid_path()
    if not p.exists():
        return None
    try:
        pid = int(p.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    if is_pid_alive(pid):
        return pid
    return None


def resolve_pythonw_executable() -> str:
    exe = Path(sys.executable)
    if os.name == "nt":
        pyw = exe.with_name("pythonw.exe")
        if pyw.exists():
            return str(pyw)
    return str(exe)


def ensure_daemon_running() -> tuple[bool, int | None]:
    """Start detached daemon if not already running. Returns (started_now, pid)."""
    existing = get_running_daemon_pid()
    if existing is not None:
        return False, existing

    # Remove stale stop flag before launching
    stop_flag = daemon_stop_flag_path()
    try:
        if stop_flag.exists():
            stop_flag.unlink()
    except OSError:
        pass

    daemon_script = Path(__file__).resolve().parent / "microbreak_daemon.py"
    py_exe = resolve_pythonw_executable()
    env = os.environ.copy()

    kwargs: dict[str, Any] = {
        "cwd": str(PLUGIN_ROOT),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
        "env": env,
    }
    if os.name == "nt":
        CREATE_NO_WINDOW = 0x08000000
        DETACHED_PROCESS = 0x00000008
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        kwargs["creationflags"] = (
            CREATE_NO_WINDOW | DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        )
    else:
        kwargs["start_new_session"] = True

    proc = subprocess.Popen([py_exe, str(daemon_script)], **kwargs)
    return True, proc.pid


def append_log(path: Path, message: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        ts = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"[{ts}] {message}\n")
    except OSError:
        pass

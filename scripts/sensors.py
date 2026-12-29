"""Context sensors: Win32 idle/window/mic detection + optional screenpipe bridge."""

from __future__ import annotations

import json
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


def get_idle_seconds() -> float:
    """Return seconds since last keyboard or mouse input (Windows native)."""
    if os.name != "nt":
        return 0.0
    import ctypes
    import ctypes.wintypes as w

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", w.UINT), ("dwTime", w.DWORD)]

    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(lii)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
        return 0.0
    tick = ctypes.windll.kernel32.GetTickCount()
    idle_ms = (tick - lii.dwTime) & 0xFFFFFFFF
    return idle_ms / 1000.0


def get_foreground_window() -> dict[str, Any]:
    """Return active foreground app stem, full exe path, title, and lock state."""
    if os.name != "nt":
        return {"app": "", "exe": "", "title": "", "locked": False}
    import ctypes
    import ctypes.wintypes as w

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return {"app": "", "exe": "", "title": "", "locked": True}

    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    title = buf.value.strip()

    pid = w.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    exe = ""
    if pid.value:
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        hproc = kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value
        )
        if hproc:
            try:
                ebuf = ctypes.create_unicode_buffer(512)
                size = w.DWORD(512)
                if kernel32.QueryFullProcessImageNameW(
                    hproc, 0, ebuf, ctypes.byref(size)
                ):
                    exe = ebuf.value
            finally:
                kernel32.CloseHandle(hproc)

    app = Path(exe).stem.lower() if exe else ""
    locked = app in ("lockapp", "logonui")
    return {
        "app": app,
        "exe": exe,
        "title": title,
        "locked": locked,
    }


def get_active_mic_apps() -> list[str]:
    """Inspect Windows ConsentStore registry for apps currently capturing microphone."""
    if os.name != "nt":
        return []
    import winreg

    apps: list[str] = []
    base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    for root_sub in (base, base + r"\NonPackaged"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, root_sub) as key:
                idx = 0
                while True:
                    try:
                        sub = winreg.EnumKey(key, idx)
                        idx += 1
                    except OSError:
                        break
                    if sub == "NonPackaged":
                        continue
                    try:
                        with winreg.OpenKey(key, sub) as sk:
                            start, _ = winreg.QueryValueEx(sk, "LastUsedTimeStart")
                            stop, _ = winreg.QueryValueEx(sk, "LastUsedTimeStop")
                            if int(start) > 0 and int(stop) == 0:
                                apps.append(sub)
                    except OSError:
                        pass
        except OSError:
            pass
    return apps


def _normalize_mic_entry(raw: str) -> str:
    # NonPackaged keys look like 'C:#Program Files#newmax#NewMax.exe'
    cleaned = raw.replace("#", "/").replace("\\", "/")
    name = Path(cleaned).stem.lower()
    return name or raw.lower()


def detect_meeting(
    fg_info: dict[str, Any],
    sensor_cfg: dict[str, Any],
    screenpipe_snapshot: dict[str, Any] | None = None,
    active_mic_raw: list[str] | None = None,
) -> dict[str, Any]:
    """Determine if the user is likely in a voice/video meeting (DND guard)."""
    if not sensor_cfg.get("meeting_dnd", True):
        return {
            "in_meeting": False,
            "reason": "",
            "active_mic_apps": [],
            "ignored_mic_apps": [],
        }

    mic_raw = active_mic_raw if active_mic_raw is not None else get_active_mic_apps()
    meeting_apps = [str(x).lower() for x in sensor_cfg.get("meeting_mic_apps", [])]
    browser_apps = [str(x).lower() for x in sensor_cfg.get("browser_apps", [])]
    ignore_apps = [str(x).lower() for x in sensor_cfg.get("ignore_mic_apps", [])]
    title_keywords = [
        str(x).lower() for x in sensor_cfg.get("meeting_title_keywords", [])
    ]

    active_names: list[str] = []
    ignored_names: list[str] = []
    matched_meeting_mic: list[str] = []
    browser_using_mic: list[str] = []

    for raw in mic_raw:
        norm = _normalize_mic_entry(raw)
        if any(ign in norm or ign in raw.lower() for ign in ignore_apps):
            ignored_names.append(norm)
            continue
        active_names.append(norm)
        if any(m in norm for m in meeting_apps):
            matched_meeting_mic.append(norm)
        elif any(b in norm for b in browser_apps):
            browser_using_mic.append(norm)

    fg_title_l = str(fg_info.get("title", "")).lower()
    fg_app_l = str(fg_info.get("app", "")).lower()
    title_has_meeting = any(kw in fg_title_l for kw in title_keywords)

    if matched_meeting_mic:
        return {
            "in_meeting": True,
            "reason": f"会议软件正在使用麦克风 ({', '.join(matched_meeting_mic)})",
            "active_mic_apps": active_names,
            "ignored_mic_apps": ignored_names,
        }

    if browser_using_mic and title_has_meeting:
        return {
            "in_meeting": True,
            "reason": f"浏览器网页会议进行中 ({fg_info.get('title', '')[:40]})",
            "active_mic_apps": active_names,
            "ignored_mic_apps": ignored_names,
        }

    if title_has_meeting and any(m in fg_app_l for m in meeting_apps):
        return {
            "in_meeting": True,
            "reason": f"处于会议窗口 ({fg_app_l})",
            "active_mic_apps": active_names,
            "ignored_mic_apps": ignored_names,
        }

    if screenpipe_snapshot and screenpipe_snapshot.get("audio_meeting_active"):
        return {
            "in_meeting": True,
            "reason": "screenpipe 检测到持续语音会议音频流",
            "active_mic_apps": active_names,
            "ignored_mic_apps": ignored_names,
        }

    return {
        "in_meeting": False,
        "reason": "",
        "active_mic_apps": active_names,
        "ignored_mic_apps": ignored_names,
    }


class ScreenpipeSensor:
    """Optional bridge to local screenpipe REST API or SQLite database."""

    def __init__(self) -> None:
        self._last_poll_at: float = 0.0
        self._cached: dict[str, Any] = {
            "available": False,
            "mode": "none",
            "audio_meeting_active": False,
            "external_agent_busy": False,
            "external_agent_hint": "",
            "last_checked_at": 0.0,
        }

    def _resolve_db_path(self, sp_cfg: dict[str, Any]) -> Path:
        custom = str(sp_cfg.get("db_path", "") or "").strip()
        if custom:
            return Path(custom).expanduser()
        return Path.home() / ".screenpipe" / "db.sqlite"

    def _http_get_json(self, url: str, timeout: float = 0.6) -> Any | None:
        req = urllib.request.Request(url, headers={"User-Agent": "smart-microbreak/0.1"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8", errors="replace"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
            return None
        return None

    def poll(self, sp_cfg: dict[str, Any], force: bool = False) -> dict[str, Any]:
        if not sp_cfg.get("enabled", True):
            return {
                "available": False,
                "mode": "disabled",
                "audio_meeting_active": False,
                "external_agent_busy": False,
                "external_agent_hint": "",
                "last_checked_at": time.time(),
            }

        interval = max(5, int(sp_cfg.get("poll_interval_sec", 15)))
        now = time.time()
        if not force and (now - self._last_poll_at) < interval:
            return self._cached

        self._last_poll_at = now
        api_url = str(sp_cfg.get("api_url", "http://localhost:3030")).rstrip("/")
        keywords = [
            str(k).lower() for k in sp_cfg.get("external_agent_keywords", [])
        ]
        detect_ext = bool(sp_cfg.get("detect_external_agents", True))

        # 1. Prefer live REST API
        health = self._http_get_json(f"{api_url}/health", timeout=0.6)
        if health is not None:
            audio_meeting = False
            ext_busy = False
            ext_hint = ""

            audio_res = self._http_get_json(
                f"{api_url}/search?content_type=audio&limit=3", timeout=0.8
            )
            if isinstance(audio_res, dict):
                items = audio_res.get("data") or []
                recent_text = " ".join(
                    str((it.get("content") or {}).get("transcription", ""))
                    for it in items
                    if isinstance(it, dict)
                ).strip()
                if len(recent_text) >= 40:
                    audio_meeting = True

            if detect_ext and keywords:
                ocr_res = self._http_get_json(
                    f"{api_url}/search?content_type=ocr&limit=3", timeout=0.8
                )
                if isinstance(ocr_res, dict):
                    for it in ocr_res.get("data") or []:
                        content = (it or {}).get("content") or {}
                        text = str(content.get("text", "")).lower()
                        app_name = str(content.get("app_name", ""))
                        for kw in keywords:
                            if kw in text:
                                ext_busy = True
                                ext_hint = f"{app_name or 'terminal'}: {kw}"
                                break
                        if ext_busy:
                            break

            self._cached = {
                "available": True,
                "mode": "http",
                "api_url": api_url,
                "audio_meeting_active": audio_meeting,
                "external_agent_busy": ext_busy,
                "external_agent_hint": ext_hint,
                "last_checked_at": now,
            }
            return self._cached

        # 2. Fallback: read-only local SQLite DB inspection
        db_path = self._resolve_db_path(sp_cfg)
        if db_path.exists():
            audio_meeting = False
            ext_busy = False
            ext_hint = ""
            try:
                uri = f"file:{urllib.parse.quote(str(db_path))}?mode=ro"
                with sqlite3.connect(uri, uri=True, timeout=0.5) as conn:
                    cur = conn.cursor()
                    try:
                        cur.execute(
                            "SELECT transcription FROM audio_transcriptions "
                            "WHERE timestamp >= datetime('now', '-2 minutes') "
                            "ORDER BY timestamp DESC LIMIT 5"
                        )
                        rows = cur.fetchall()
                        joined = " ".join(str(r[0] or "") for r in rows).strip()
                        if len(joined) >= 40:
                            audio_meeting = True
                    except sqlite3.Error:
                        pass

                    if detect_ext and keywords:
                        try:
                            cur.execute(
                                "SELECT text FROM ocr_text "
                                "ORDER BY rowid DESC LIMIT 5"
                            )
                            for (txt,) in cur.fetchall():
                                low = str(txt or "").lower()
                                for kw in keywords:
                                    if kw in low:
                                        ext_busy = True
                                        ext_hint = f"screenpipe-ocr: {kw}"
                                        break
                                if ext_busy:
                                    break
                        except sqlite3.Error:
                            pass
            except sqlite3.Error:
                pass

            self._cached = {
                "available": True,
                "mode": "sqlite",
                "db_path": str(db_path),
                "audio_meeting_active": audio_meeting,
                "external_agent_busy": ext_busy,
                "external_agent_hint": ext_hint,
                "last_checked_at": now,
            }
            return self._cached

        self._cached = {
            "available": False,
            "mode": "none",
            "audio_meeting_active": False,
            "external_agent_busy": False,
            "external_agent_hint": "",
            "last_checked_at": now,
        }
        return self._cached

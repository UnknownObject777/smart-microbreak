"""Multi-channel non-blocking notifications: Windows Toast, harmonic chime, TTS, Telegram/Webhook."""

from __future__ import annotations

import base64
import html
import json
import math
import os
import struct
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from typing import Any

from common import append_log, daemon_log_path, sounds_dir

POWERSHELL_APP_ID = (
    r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
)


def _generate_chime_wav(path: Path, notes: list[tuple[float, float, float]]) -> Path:
    """Synthesize a soft harmonic bell WAV once (zero dependencies)."""
    if path.exists() and path.stat().st_size > 100:
        return path
    sample_rate = 22050
    total_dur = max(start + dur for _, start, dur in notes) + 0.08
    total_samples = int(sample_rate * total_dur)
    buf = [0.0] * total_samples

    for freq, start_s, dur_s in notes:
        i0 = int(start_s * sample_rate)
        n = int(dur_s * sample_rate)
        for j in range(n):
            idx = i0 + j
            if idx >= total_samples:
                break
            t = j / sample_rate
            attack = min(1.0, t / 0.015)
            decay = math.exp(-t * (5.0 / max(dur_s, 0.1)))
            env = attack * decay
            # Warm fundamental + gentle 2nd harmonic
            val = (
                0.72 * math.sin(2.0 * math.pi * freq * t)
                + 0.20 * math.sin(2.0 * math.pi * freq * 2.0 * t)
            )
            buf[idx] += 0.38 * env * val

    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for sample in buf:
            clamped = max(-0.95, min(0.95, sample))
            frames.extend(struct.pack("<h", int(clamped * 32767)))
        wf.writeframes(bytes(frames))
    return path


def ensure_sound_assets() -> dict[str, Path]:
    sdir = sounds_dir()
    # Gentle calming two-note ascending interval (C5 -> E5) for micro-break
    break_wav = _generate_chime_wav(
        sdir / "break_chime.wav",
        [(523.25, 0.0, 0.32), (659.25, 0.14, 0.42)],
    )
    # Crisp uplifting three-note triad (E5 -> G#5 -> B5) for task completion recall
    recall_wav = _generate_chime_wav(
        sdir / "recall_chime.wav",
        [(659.25, 0.0, 0.22), (830.61, 0.11, 0.24), (987.77, 0.22, 0.38)],
    )
    # Soft meditative chime (D5 -> A5) for flow natural breakpoint
    flow_wav = _generate_chime_wav(
        sdir / "flow_chime.wav",
        [(587.33, 0.0, 0.35), (880.00, 0.16, 0.45)],
    )
    return {"break": break_wav, "recall": recall_wav, "flow": flow_wav}


def _spawn_hidden_powershell(ps_script: str, wait: bool = False) -> bool:
    if os.name != "nt":
        return False
    encoded = base64.b64encode(ps_script.encode("utf-16-le")).decode("ascii")
    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-WindowStyle",
        "Hidden",
        "-EncodedCommand",
        encoded,
    ]
    CREATE_NO_WINDOW = 0x08000000
    try:
        if wait:
            res = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=12,
                check=False,
            )
            return res.returncode == 0
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
            close_fds=True,
        )
        return True
    except (OSError, subprocess.SubprocessError) as exc:
        append_log(daemon_log_path(), f"PowerShell dispatch error: {exc}")
        return False


def send_windows_toast(
    title: str,
    body: str,
    silent: bool = True,
    wait: bool = False,
) -> bool:
    if os.name != "nt":
        return False
    t_esc = html.escape(title, quote=True)
    b_esc = html.escape(body, quote=True)
    audio_xml = '<audio silent="true"/>' if silent else ""
    xml_str = (
        f'<toast><visual><binding template="ToastGeneric">'
        f"<text>{t_esc}</text><text>{b_esc}</text>"
        f"</binding></visual>{audio_xml}</toast>"
    )
    # Single-quote safe PowerShell literal
    xml_ps = xml_str.replace("'", "''")
    ps = f"""
$ErrorActionPreference = 'Stop'
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml('{xml_ps}')
$toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
$notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{POWERSHELL_APP_ID}')
$notifier.Show($toast)
"""
    return _spawn_hidden_powershell(ps, wait=wait)


def play_chime(kind: str = "break") -> bool:
    if os.name != "nt":
        return False
    try:
        import winsound

        assets = ensure_sound_assets()
        wav_path = assets.get(kind, assets["break"])
        winsound.PlaySound(
            str(wav_path), winsound.SND_FILENAME | winsound.SND_ASYNC
        )
        return True
    except Exception as exc:
        append_log(daemon_log_path(), f"Chime error: {exc}")
        return False


def speak_windows_tts(
    text: str,
    volume: int = 72,
    rate: int = 0,
    lang: str = "zh",
    wait: bool = False,
) -> bool:
    if os.name != "nt" or not text.strip():
        return False
    vol = max(10, min(100, int(volume)))
    rt = max(-6, min(6, int(rate)))
    txt_ps = text.replace("'", "''")
    culture_prefix = "en" if lang == "en" else "zh"
    ps = f"""
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$voice = $synth.GetInstalledVoices() | Where-Object {{ $_.Enabled -and $_.VoiceInfo.Culture.Name.ToLower().StartsWith('{culture_prefix}') }} | Select-Object -First 1
if ($voice) {{ $synth.SelectVoice($voice.VoiceInfo.Name) }}
$synth.Volume = {vol}
$synth.Rate = {rt}
$synth.Speak('{txt_ps}')
$synth.Dispose()
"""
    return _spawn_hidden_powershell(ps, wait=wait)


def _post_json(url: str, payload: dict[str, Any], timeout: float = 5.0) -> bool:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "smart-microbreak/0.1",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        append_log(daemon_log_path(), f"Webhook POST failed ({url[:48]}): {exc}")
        return False


def send_telegram(bot_token: str, chat_id: str, title: str, body: str) -> bool:
    if not bot_token or not chat_id:
        return False
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    return _post_json(
        url,
        {
            "chat_id": chat_id,
            "text": f"{title}\n{body}",
            "disable_web_page_preview": True,
        },
    )


def send_webhook(url: str, kind: str, title: str, body: str, event_type: str) -> bool:
    if not url:
        return False
    kind_l = (kind or "generic").lower()
    if kind_l == "bark":
        base = url.rstrip("/")
        t = urllib.parse.quote(title, safe="")
        b = urllib.parse.quote(body, safe="")
        try:
            with urllib.request.urlopen(f"{base}/{t}/{b}", timeout=5.0) as resp:
                return 200 <= resp.status < 300
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            append_log(daemon_log_path(), f"Bark push failed: {exc}")
            return False
    if kind_l == "feishu":
        return _post_json(
            url, {"msg_type": "text", "content": {"text": f"{title}\n{body}"}}
        )
    if kind_l in ("wecom", "dingtalk"):
        return _post_json(
            url, {"msgtype": "text", "text": {"content": f"{title}\n{body}"}}
        )
    return _post_json(
        url,
        {
            "source": "smart-microbreak",
            "event": event_type,
            "title": title,
            "body": body,
        },
    )


def dispatch_notification(
    cfg: dict[str, Any],
    *,
    event_type: str,
    title: str,
    body: str,
    voice_text: str = "",
    dry_run: bool = False,
    wait_local: bool = False,
    override_voice: bool | None = None,
) -> dict[str, Any]:
    """Dispatch notification across configured channels without blocking."""
    ncfg = cfg.get("notifications", {})
    lang = str(cfg.get("language", "zh"))
    channels_used: list[str] = []

    use_toast = bool(ncfg.get("toast", True))
    use_chime = bool(ncfg.get("chime", True))
    if override_voice is not None:
        use_voice = override_voice
    elif event_type == "recall":
        use_voice = bool(ncfg.get("voice_on_recall", False))
    else:
        use_voice = bool(ncfg.get("voice", True))

    tg = ncfg.get("telegram", {})
    use_tg = bool(tg.get("enabled") and tg.get("bot_token") and tg.get("chat_id"))

    wh = ncfg.get("webhook", {})
    use_wh = bool(wh.get("enabled") and wh.get("url"))

    if dry_run:
        if use_toast:
            channels_used.append("toast(dry-run)")
        if use_chime:
            channels_used.append("chime(dry-run)")
        if use_voice and voice_text:
            channels_used.append("voice(dry-run)")
        if use_tg:
            channels_used.append("telegram(dry-run)")
        if use_wh:
            channels_used.append("webhook(dry-run)")
        return {
            "event_type": event_type,
            "title": title,
            "body": body,
            "voice_text": voice_text if use_voice else "",
            "channels": channels_used,
            "dry_run": True,
        }

    if use_chime:
        chime_kind = "recall" if event_type == "recall" else ("flow" if event_type == "flow" else "break")
        if play_chime(chime_kind):
            channels_used.append("chime")

    if use_toast:
        # Keep toast XML silent when we already play our custom harmonic chime or voice
        if send_windows_toast(
            title, body, silent=(use_chime or use_voice), wait=wait_local
        ):
            channels_used.append("toast")

    if use_voice and voice_text:
        if speak_windows_tts(
            voice_text,
            volume=int(ncfg.get("voice_volume", 72)),
            rate=int(ncfg.get("voice_rate", 0)),
            lang=lang,
            wait=wait_local,
        ):
            channels_used.append("voice")

    if use_tg:
        channels_used.append("telegram")
        threading.Thread(
            target=send_telegram,
            args=(str(tg["bot_token"]), str(tg["chat_id"]), title, body),
            daemon=True,
        ).start()

    if use_wh:
        channels_used.append("webhook")
        threading.Thread(
            target=send_webhook,
            args=(
                str(wh["url"]),
                str(wh.get("kind", "generic")),
                title,
                body,
                event_type,
            ),
            daemon=True,
        ).start()

    return {
        "event_type": event_type,
        "title": title,
        "body": body,
        "channels": channels_used,
        "dry_run": False,
    }

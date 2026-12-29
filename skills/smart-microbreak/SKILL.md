---
name: smart-microbreak
description: >-
  Manage and inspect Smart Micro-Break (智能微休息) across Antigravity, Claude Code,
  Codex, Pi (派), and DSH: check live focus streak, flow-protection armed state,
  meeting DND, active agent sources, and screenpipe status; view daily focus and
  micro-break reports; trigger test break/recall notifications; tune thresholds,
  presets, voice TTS, quiet hours, Telegram or Webhook channels; snooze alerts;
  and control the shared background monitor daemon. Use when the user mentions
  智能微休息, 微休息, 护眼提醒, 久坐提醒, 心流保护, AI思考休息, screenpipe休息,
  micro-break, or asks to configure/check break reminders.
---

# Smart Micro-Break (智能微休息)

Control and inspect the shared zero-dependency **Smart Micro-Break** daemon (`~/.smart-microbreak/`), which unites lifecycle hooks from **Antigravity**, **Claude Code**, **Codex**, **Pi**, and **DSH**:

- **Mode A — AI 思考/长任务窗口期微休息 + 回调召回**: Detects long AI thinking or heavy build/test/subagent tool runs across all connected agents, invites the user to look away / stretch, credits real rest time back to fatigue, and plays a recall chime upon completion.
- **Mode B — 认知负荷心流保护防久坐**: Tracks continuous active screen focus via native Win32 sensors (and optional `screenpipe`). After 45 minutes while not in a voice meeting, enters **armed** state without interrupting flow, then nudges at the next natural breakpoint (app/tab switch, 10s typing pause, or AI turn completion).

## Quick Commands

Locate the shared CLI (works regardless of which agent host you are in):

```powershell
$CLI = @(
  "$env:USERPROFILE\.smart-microbreak\core\scripts\microbreak_cli.py",
  "$env:USERPROFILE\.gemini\config\plugins\smart-microbreak\scripts\microbreak_cli.py"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
```

### 1. Live Status & Daily Report

```powershell
python "$CLI" status
python "$CLI" report --days 7
```

Pass `--json` for structured data.

### 2. Test Notifications Immediately

```powershell
python "$CLI" test --type break
python "$CLI" test --type recall
python "$CLI" test --type flow
python "$CLI" test --type break --dry-run
python "$CLI" test --type break --no-voice
```

### 3. Configure Thresholds, Presets & Channels (Hot-Reloaded in 1s)

```powershell
python "$CLI" config show
python "$CLI" config preset demo        # balanced | gentle | strict | demo
python "$CLI" config set notifications.voice false
python "$CLI" config set agent_window.thinking_threshold_sec 15
python "$CLI" config set flow_protection.focus_limit_sec 2700
python "$CLI" config set quiet_hours.enabled true
python "$CLI" config set quiet_hours.start 23:00
python "$CLI" config set quiet_hours.end 08:00

# Telegram mobile push
python "$CLI" config set notifications.telegram.enabled true
python "$CLI" config set notifications.telegram.bot_token "<BOT_TOKEN>"
python "$CLI" config set notifications.telegram.chat_id "<CHAT_ID>"

# Bark / Feishu / WeCom / DingTalk / generic Webhook
python "$CLI" config set notifications.webhook.enabled true
python "$CLI" config set notifications.webhook.kind bark
python "$CLI" config set notifications.webhook.url "https://api.day.app/<KEY>"
```

### 4. Daemon Control, Snooze & Multi-Host Diagnostics

```powershell
python "$CLI" daemon start
python "$CLI" daemon stop
python "$CLI" daemon restart
python "$CLI" snooze 30
python "$CLI" snooze off
python "$CLI" screenpipe status
python "$CLI" screenpipe guide
python "$CLI" doctor
```

## Notes for the Agent

- All 5 agent hosts share `~/.smart-microbreak/` and a single background daemon.
- Config changes hot-reload within 1 second (no daemon restart required).
- If a background audio utility is misdetected as a voice meeting, inspect `status` and add its process stem to `sensors.ignore_mic_apps`.
- Always read live output from `status` or `report` rather than estimating stats.

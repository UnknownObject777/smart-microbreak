---
name: smart-microbreak
description: >-
  Manage and inspect the Smart Micro-Break (智能微休息) plugin for Antigravity:
  check live focus streak, flow-protection armed state, meeting DND, and screenpipe
  status; view daily focus and micro-break reports; trigger test break/recall
  notifications; tune thresholds, presets, voice TTS, quiet hours, Telegram or
  Webhook channels; snooze alerts; and control the background monitor daemon.
  Use when the user mentions 智能微休息, 微休息, 护眼提醒, 久坐提醒, 心流保护,
  AI思考休息, screenpipe休息, micro-break, or asks to configure/check break reminders.
---

# Smart Micro-Break (智能微休息)

Control and inspect the local zero-dependency **Smart Micro-Break** engine, which combines:

- **Mode A — AI 思考/长任务窗口期微休息 + 回调召回**: Antigravity lifecycle hooks (`SessionStart`, `PreInvocation`, `PreToolUse`, `PostToolUse`, `Stop`) notify a lightweight background daemon when the agent enters deep thinking or long-running tools (`run_command`, `run_workflow`, `invoke_subagent`), invite the user to look away / stretch, credit actual rest time back to fatigue, and chime/notify to recall the user upon completion.
- **Mode B — 认知负荷心流保护防久坐**: Tracks continuous active screen focus via Windows native Win32 sensors (and optional `screenpipe` OCR/audio). After 45 minutes (configurable) while not in a voice meeting, enters an **armed** state without interrupting flow, then nudges at the next natural breakpoint (app/tab switch, 10s typing pause, or AI turn completion).

## Quick Commands

All commands use the bundled CLI:

```powershell
$CLI = "$env:USERPROFILE\.gemini\config\plugins\smart-microbreak\scripts\microbreak_cli.py"
```

### 1. Live Status & Daily Report

```powershell
python "$CLI" status
python "$CLI" report --days 7
```

Use `--json` when you want structured fields to render a summary table or visual report.

### 2. Test Notifications Immediately

```powershell
# Mode A: AI thinking window break invitation
python "$CLI" test --type break

# Mode A: Task completion recall chime + toast
python "$CLI" test --type recall

# Mode B: Flow-protection natural breakpoint reminder
python "$CLI" test --type flow

# Dry-run without popping up toast/sound, or mute voice
python "$CLI" test --type break --dry-run
python "$CLI" test --type break --no-voice
```

### 3. Configure Thresholds, Presets & Channels (Hot-Reloaded in 1s)

```powershell
# View full current configuration
python "$CLI" config show

# Switch preset: balanced (default) | gentle (no voice) | strict | demo (fast thresholds for trying out)
python "$CLI" config preset demo
python "$CLI" config preset balanced

# Tune individual settings with dotted keys
python "$CLI" config set notifications.voice false
python "$CLI" config set agent_window.thinking_threshold_sec 15
python "$CLI" config set flow_protection.focus_limit_sec 2700
python "$CLI" config set quiet_hours.enabled true
python "$CLI" config set quiet_hours.start 23:00
python "$CLI" config set quiet_hours.end 08:00

# Enable Telegram mobile push
python "$CLI" config set notifications.telegram.enabled true
python "$CLI" config set notifications.telegram.bot_token "<BOT_TOKEN>"
python "$CLI" config set notifications.telegram.chat_id "<CHAT_ID>"

# Enable Bark / Feishu / WeCom / DingTalk / custom Webhook
python "$CLI" config set notifications.webhook.enabled true
python "$CLI" config set notifications.webhook.kind bark
python "$CLI" config set notifications.webhook.url "https://api.day.app/<KEY>"
```

### 4. Daemon Control, Snooze & Diagnostics

```powershell
# Start / stop / restart background monitor daemon
python "$CLI" daemon start
python "$CLI" daemon stop
python "$CLI" daemon restart

# Snooze notifications for 30 minutes, or cancel snooze
python "$CLI" snooze 30
python "$CLI" snooze off

# Optional screenpipe check & setup guide
python "$CLI" screenpipe status
python "$CLI" screenpipe guide

# Full self-diagnostic
python "$CLI" doctor
```

## Notes for the Agent

- Config edits take effect automatically within 1 second (the daemon hot-reloads `data/config.json`).
- If a user's background audio utility is misdetected as a voice meeting, inspect `status` (`active_mic_apps`) and add the app stem to `sensors.ignore_mic_apps`.
- Do not fabricate focus stats; always read live output from `status` or `report`.

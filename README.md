<p align="center">
  <img src="assets/logo.svg" width="96" height="96" alt="Smart Micro-Break Logo" />
</p>

<h1 align="center">Smart Micro-Break 智能微休息</h1>

<p align="center">
  <strong>Agent-Aware Micro-Break &amp; Flow-Protected Anti-Sedentary Plugin for Google Antigravity</strong><br/>
  基于 Agent 状态感知与心流保护的智能健康微休息插件 · 零外部依赖 · 可选联动 screenpipe 与 Telegram
</p>

<p align="center">
  <a href="https://github.com/UnknownObject777/smart-microbreak/actions/workflows/ci.yml"><img src="https://github.com/UnknownObject777/smart-microbreak/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B%20stdlib%20only-3776AB?logo=python&logoColor=white" alt="Python stdlib only" />
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?logo=windows&logoColor=white" alt="Windows" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-10B981" alt="MIT License" /></a>
</p>

---

打破传统番茄钟“到点强行弹窗、一刀斩断心流”的痛点，将屏幕健康管理升级为**上下文感知的智能微休息**：
趁 AI 深度思考或跑长命令的几十秒“见缝插针”远眺拉伸，任务完成自动提示音召回；持续高强度专注超 45 分钟后进入“待提醒状态”，绝不打断写代码，等到你切换应用或停顿 10 秒的自然断点才温和提醒。

## 核心玩法

### 玩法 A：「AI 思考 / 长任务窗口期」见缝插针休息 + 回调召回
- **原生 Hook 实时感知**：通过 Antigravity `hooks.json` 挂接 `SessionStart`、`PreInvocation`、`PreToolUse`、`PostToolUse`、`Stop`，毫秒级异步上报状态，零阻塞。遇到 `ask_question` 等等待用户输入的步骤自动暂停计时。
- **智能阈值触发**：
  - AI 深度思考持续 ≥ `20s`
  - 单轮多步连续忙碌 ≥ `30s`
  - 重型任务（`pytest`、`npm/cargo/docker build`、`train`、`ffmpeg`、`run_workflow`、`invoke_subagent`）运行 ≥ `10s`
- **回调闭环召回**：待 `Stop` 到达任务完成时，自动播放柔和清脆的三音召回提示音 + 弹窗通知（可选手机端推送），通知你回来验收结果。
- **有效微休息抵扣**：如果你在 AI 等待期真的离开了键鼠 ≥ `20s`，系统自动记入一次「有效微休息」，并从久坐连续专注计时中抵扣 `5` 分钟疲劳值。

### 玩法 B：基于认知负荷的「心流保护」防久坐
- **不打断心流**：通过 Win32 原生键鼠空闲（`GetLastInputInfo`）与前台窗口检测累计连续盯屏时长；超过 `45` 分钟且未在语音会议中时，进入 **Armed（待提醒状态）**，绝不强行弹窗。
- **自然断点触发**：在 Armed 状态下，一旦检测到**切换应用 / 浏览器标签页**、**打字停顿 ≥ 10 秒**或 **AI 本轮任务刚好完成**，立刻温和弹出护眼与拉伸建议。
- **语音会议免打扰**：通过 Windows `ConsentStore\microphone` + 会议进程/标题检测识别腾讯会议、飞书、钉钉、Zoom、Teams、Discord、Google Meet 等通话场景，并自动过滤常驻后台音频工具（如 OBS、语音输入辅助工具）防止误判。
- **自然离屏清零**：离开键鼠或锁屏 ≥ `2` 分钟，自动清零连续专注计时并记入「自然休息」。

### 多通道无阻塞提醒 & 可选增强
- **开箱即用**：Windows 原生 WinRT Toast + 纯 Python 实时合成柔音谐波提示音 WAV + 离线中文语音播报（`System.Speech`）。
- **手机端推送**：零依赖内置 Telegram Bot、Bark、飞书、企业微信、钉钉及通用 JSON Webhook。
- **Screenpipe 自动增强**：本机安装并运行 `screenpipe`（`http://localhost:3030` 或 `~/.screenpipe/db.sqlite`）后自动发现，无需重启插件即可解锁跨终端 OCR（感知 Claude Code / Codex / Ollama 等外部 AI 长任务）及音频转写级会议检测。

## 工作原理

```mermaid
flowchart LR
    A["Antigravity Lifecycle Hooks\n(PreInvocation / PreToolUse / Stop)"] -->|"<100ms 原子写入"| S["agent_state.json"]
    W["Win32 Native Sensors\n(Idle / Foreground / Mic)"] --> D
    SP["Optional Screenpipe\n(HTTP :3030 / SQLite)"] -.-> D
    S --> D["microbreak_daemon.py\n(单实例状态机 · 热重载配置)"]
    D -->|"玩法 A: 思考窗口 / 回调召回"| N["Multi-Channel Notifier\n(Toast / 柔音WAV / 中文TTS / Telegram)"]
    D -->|"玩法 B: 心流 Armed -> 自然断点"| N
    D --> R["stats.json\n(每日专注与微休息报告)"]
```

## 快速安装（Windows + Antigravity）

### 方式一：一行 PowerShell 命令安装（推荐）

```powershell
irm https://raw.githubusercontent.com/UnknownObject777/smart-microbreak/main/install.ps1 | iex
```

### 方式二：直接 `git clone` 到 Antigravity 全局插件目录

```powershell
git clone https://github.com/UnknownObject777/smart-microbreak.git "$env:USERPROFILE\.gemini\config\plugins\smart-microbreak"
python "$env:USERPROFILE\.gemini\config\plugins\smart-microbreak\scripts\microbreak_cli.py" daemon start
```

Antigravity 会自动发现 `~/.gemini/config/plugins/smart-microbreak/`，下一轮对话起即自动生效。

## 在 Antigravity 中直接使用

安装后可直接在对话里用自然语言控制插件（由内置 Skill 自动调用 CLI）：

- `"查看智能微休息当前状态和今日专注报告"`
- `"测试一次 AI 思考窗口微休息提醒和完成召回"`
- `"把智能微休息切到 demo 预设试一下"`（试完再说 `"切回 balanced 预设"`）
- `"关闭语音播报，只保留弹窗和提示音"`
- `"暂停微休息提醒 30 分钟"`
- `"帮我配置 Telegram / Bark 手机推送"`

## 预设与常用 CLI 命令

```powershell
$CLI = "$env:USERPROFILE\.gemini\config\plugins\smart-microbreak\scripts\microbreak_cli.py"

python "$CLI" status                        # 实时专注进度、心流状态、会议免打扰与传感状态
python "$CLI" report --days 7               # 最近 7 天专注与微休息统计报告
python "$CLI" test --type break             # 测试 AI 思考窗口休息提醒
python "$CLI" test --type recall            # 测试任务完成召回提示
python "$CLI" test --type flow              # 测试心流自然断点防久坐提醒
python "$CLI" snooze 30                     # 勿扰暂停 30 分钟（snooze off 立即恢复）
python "$CLI" config preset demo            # 切换预设：balanced | gentle | strict | demo
python "$CLI" config set notifications.voice false
python "$CLI" screenpipe guide              # 查看 screenpipe 增强联动指南
python "$CLI" doctor                        # 环境与组件完整自检
```

| 预设 | AI 思考阈值 | 重型任务阈值 | 冷却间隔 | 心流专注上限 | 中文语音 | 适用场景 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `balanced`（默认） | 20s | 10s | 10 min | 45 min | 开（召回仅提示音） | 日常高强度开发 |
| `gentle` | 30s | 15s | 15 min | 50 min | 关 | 办公安静环境 / 低打扰 |
| `strict` | 15s | 8s | 5 min | 30 min | 开（含召回） | 护眼与肩颈重点防护 |
| `demo` | 8s | 5s | 30s | 2 min | 开 | 安装后快速体验效果 |

## 目录结构

```text
smart-microbreak/
├── plugin.json                  # Antigravity 插件清单
├── hooks.json                   # Antigravity 生命周期 Hook 注册
├── install.ps1                  # Windows 一键安装/更新脚本
├── assets/logo.svg              # 插件矢量图标
├── skills/smart-microbreak/
│   └── SKILL.md                 # Agent 对话交互技能
├── scripts/
│   ├── run_hook.cmd             # Windows 便携 Python 自动定位包装器
│   ├── hook_handler.py          # <100ms 非阻塞 Hook 事件写入器
│   ├── microbreak_daemon.py     # 单实例后台状态机守护进程
│   ├── microbreak_cli.py        # 状态/报告/配置/预设/测试/自检 CLI
│   ├── sensors.py               # Win32 空闲/窗口/麦克风 + screenpipe 传感
│   ├── notifier.py              # WinRT Toast / 合成柔音 WAV / 中文 TTS / Webhook
│   ├── common.py                # 配置热重载与原子持久化
│   └── test_microbreak.py       # 自动化单元测试与 Hook 协议回归测试
└── .github/workflows/ci.yml     # Windows + Ubuntu 自动化 CI
```

## License

[MIT](LICENSE) © 2026 UnknownObject777

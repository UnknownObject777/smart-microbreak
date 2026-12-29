<p align="center">
  <img src="assets/logo.svg" width="96" height="96" alt="Smart Micro-Break Logo" />
</p>

<h1 align="center">Smart Micro-Break 智能微休息</h1>

<p align="center">
  <strong>Multi-Agent Micro-Break &amp; Flow-Protected Anti-Sedentary Plugin</strong><br/>
  把 AI 思考与长任务的等待缝隙变成健康微休息 · 用认知自然断点取代粗暴番茄钟<br/>
  支持 <strong>Antigravity · Claude Code · Codex · Pi (派) · DSH (dsh-go)</strong> 五端联动 · 零外部依赖
</p>

<p align="center">
  <a href="https://github.com/UnknownObject777/smart-microbreak/actions/workflows/ci.yml"><img src="https://github.com/UnknownObject777/smart-microbreak/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <img src="https://img.shields.io/badge/Agents-Antigravity%20%7C%20Claude%20Code%20%7C%20Codex%20%7C%20Pi%20%7C%20DSH-0F766E" alt="Supported Agents" />
  <img src="https://img.shields.io/badge/Python-3.10%2B%20stdlib%20only-3776AB?logo=python&logoColor=white" alt="Python stdlib only" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-10B981" alt="MIT License" /></a>
</p>

<p align="center">
  <img src="assets/promo-poster-zh.jpg" alt="Smart Micro-Break 智能微休息 封面海报" width="100%" />
</p>

<details>
  <summary>English Overview Poster / 英文版海报预览</summary>
  <p align="center">
    <img src="assets/promo-poster-en.jpg" alt="Smart Micro-Break English Launch Poster" width="100%" />
  </p>
</details>

---

## 核心设计思想（Design Philosophy）

传统番茄钟在 AI 编程时代已经过时了：**当你正处于深度写代码的心流中，25 分钟闹钟响起把你硬生生拽出来；而真正有空喘口气的几十秒（AI 正在深度思考、跑单测、跑编译），你却死死盯着转圈的光标白白耗干眼睛。**

`Smart Micro-Break` 围绕四条极简但反直觉的设计原则构建：

### 1. 把「被动等待缝隙」翻转为「主动微休息窗口」（Idle-Gap Harvesting）
- AI 时代的工作节奏不再是匀速的，而是**「高频交互 ↔ 长耗时推理/执行」**交替出现。
- 与其硬抠休息时间，不如直接**收割 AI 正在深度思考（≥ 20s）或执行重型命令（`pytest` / `build` / `docker` / `train` / 子智能体 ≥ 10s）的等待窗口**，顺势提醒你远眺窗外 20 秒、转转肩颈。
- **回调召回闭环（Callback Recall）**：很多人等待时不敢走开，是因为怕 AI 做完了自己不知道。任务完成（`Stop` / `agent_end` / `turn/end`）时立刻发出清脆三音召回提示（可选手机推送），彻底消除离屏焦虑。
- **真实休息正向激励**：如果你在 AI 等待窗口期间真的离开了键鼠 ≥ 20 秒，系统自动记入一次「有效微休息」，并从久坐疲劳计时中反向抵扣 5 分钟。

### 2. 基于认知负荷的「心流保护」（Flow-Protected Natural Breakpoint）
- 专注时长满 45 分钟后，系统**绝不立刻弹窗打断你**，而是静默进入 **Armed（待提醒状态）**。
- 像一位懂分寸的副驾，它只等待真正的**自然认知断点**出现才温和开口：
  - **切换应用或浏览器标签页**（注意力本来就在切换）
  - **打字与操作停顿 ≥ 10 秒**（一个思考单元刚告一段落）
  - **AI 本轮任务刚好结束**（刚准备切到下一轮对话）
- **精准免打扰与避让**：正在语音/视频会议中绝不弹窗（且内置后台常驻语音工具白名单防止误判）；AI 正在等你确认权限或回答问题（`ask_question` / `PermissionRequest` / `tool_approval_requested`）时自动暂停 AI 窗口计时。

### 3. 一套共享大脑 + 多端极薄适配（One Shared Brain, Thin Host Adapters）
- 现代极客往往同时混用 Antigravity、Claude Code、Codex、Pi（派）与 DSH（dsh-go）。如果每个工具各自跑一套提醒脚本，就会互相打架、重复弹窗、专注计时割裂。
- 我们采用**单写者解耦 + 共享单实例守护进程（`~/.smart-microbreak/`）**：
  - 每个 AI 宿主只通过极薄的原生适配器，以 `<100ms` 非阻塞方式上报标准化生命周期事件（`thinking_start` / `tool_start` / `waiting_user` / `tool_end` / `stop`）。
  - 全机只跑 **1 个**由 OS 命名互斥锁保护的后台状态机，统一维护跨工具专注时间线、冷却窗口与每日健康统计，并在通知标题里清晰标出是哪个 Agent 在工作。

### 4. 零依赖开箱即用，向外渐进增强（Zero-Dependency Core, Progressive Sensing）
- 核心仅使用 Python 标准库 + Windows 原生 API（Win32 键鼠空闲/前台窗口/麦克风注册表 + WinRT Toast + 纯 Python 合成谐波柔音 WAV + 离线中文 TTS），**无需安装任何重型依赖即可秒级跑通**。
- 同时把扩展面完全敞开：本机装了 `screenpipe` 后自动无感升级为跨终端 OCR + 音频转写感知；填上 Telegram / Bark / 飞书 / 企微 / 钉钉 Webhook，离开工位也能在手机收到召回。

---

## 欢迎大家制作「威力加强版」！（Fork & Power-Up Ideas）

这个项目刻意保持**最小可行内核 + 清晰的开放协议**，定位为一个**“开箱即用、极易魔改”的参考骨架**。非常欢迎大家 Fork、提 PR，或者直接基于它做出各种脑洞大开的**威力加强版**！

这里抛砖引玉几个特别酷的加强方向（完整协议与扩展点见 [CONTRIBUTING.md](CONTRIBUTING.md)）：

- **桌面交互加强版**：系统托盘常驻图标 + 专注圆环、桌面悬浮灵动岛（Dynamic Island）胶囊、休息倒计时柔光遮罩、或者联动 **Live2D / 桌宠**在 AI 思考时拉着你一起做颈椎操。
- **多模态传感加强版**：深度接入 `screenpipe` 自定义 Pipe、基于轻量摄像头的**坐姿/眨眼频率检测**、接入 **Apple Watch / 手环 HRV 与久坐状态**、或者根据打字速率与窗口切换频次建模更精细的认知负荷曲线。
- **跨平台加强版**：补齐 **macOS 原生传感与通知**（`IOKit HIDIdleTime` + `osascript` / `terminal-notifier` + `say`）与 **Linux 桌面版**（`xprintidle` / Wayland idle + `notify-send`）。
- **更多 AI 宿主适配器**：接入 **Cursor、Windsurf、OpenCode、Zed、Aider、Cline、VS Code Copilot**——只需按统一协议向 `hook_handler.py` 喂入几个 JSON 事件即可接入同一个共享守护进程。
- **赛博硬件 / 智能家居联动版**：接入 **Home Assistant / 米家 / ESP32 桌面小屏**——AI 开始深度思考时自动把桌面氛围灯调暖、久坐 Armed 触发时轻轻闪灯提醒起身喝水、任务完成时桌面屏幕亮起绿灯召回。
- **游戏化与数据可视化加强版**：本地 Web 健康仪表盘、每日专注热力图、连续护眼打卡成就系统与周报推送。

> 哪怕只改了一个有趣的小特性，也欢迎提交 PR、开 Issue 讨论，或者在 Issue / Discussions 里晒出你的「威力加强版」仓库链接！

---

## 工作原理

```mermaid
flowchart LR
    AGY["Antigravity\n(hooks.json)"] --> H
    CC["Claude Code\n(settings.json / .claude-plugin)"] --> H
    CX["Codex\n(hooks.json / .codex-plugin)"] --> H
    PI["Pi 派 / OMP\n(smart-microbreak.ts)"] --> H
    DSH["DSH / dsh-go\n(Cordis + 原生状态条/面板)"] --> H
    EXT["你的新宿主 / 威力加强版\n(任意 CLI / IDE / 硬件)"] -.-> H

    H["hook_handler.py\n(多端事件归一化)"] -->|"<100ms 原子写入"| S["~/.smart-microbreak/\nagent_state.json"]
    W["Win32 原生传感\n(空闲 / 前台 / 麦克风)"] --> D
    SP["可选 Screenpipe\n(HTTP :3030 / SQLite)"] -.-> D
    S --> D["microbreak_daemon.py\n(全局单实例状态机)"]
    D -->|"玩法 A: 思考窗口 + 回调召回"| N["WinRT Toast / 柔音WAV / 中文TTS / Telegram"]
    D -->|"玩法 B: 心流 Armed -> 自然断点"| N
    D -->|"实时状态回写"| DSH
```

## 五端支持矩阵

| 宿主平台 | 插件/适配器形态 | 实时感知事件 | 原生交互能力 |
| :--- | :--- | :--- | :--- |
| **Antigravity** | 原生插件（`plugin.json` + `hooks.json` + `SKILL.md`） | `SessionStart` / `PreInvocation` / `PreToolUse` / `PostToolUse` / `Stop` | 对话自然语言控制 + CLI |
| **Claude Code** | `.claude-plugin/` + `hooks/hooks.json`（支持无损合并 `~/.claude/settings.json`） | `SessionStart` / `UserPromptSubmit` / `PreToolUse` / `PostToolUse` / `PermissionRequest` / `Stop` | Skill + CLI（自动保留已有 Hook） |
| **Codex** | `.codex-plugin/` + `.agents/plugins/` + `~/.codex/hooks.json` + `openai.yaml` | `SessionStart` / `UserPromptSubmit` / `PreToolUse` / `PostToolUse` / `PermissionRequest` / `Stop` | `$smart-microbreak` Skill（不改 `config.toml`） |
| **Pi（派 / OMP）** | 原生 TS 扩展 [`adapters/pi/smart-microbreak.ts`](adapters/pi/smart-microbreak.ts) | `session_start` / `agent_start` / `tool_call` / `tool_execution_*` / `tool_approval_*` / `agent_end` | TUI 原生命令 `/microbreak` |
| **DSH（dsh-go）** | 原生 Cordis 包 [`adapters/dsh/`](adapters/dsh/)（`dsh-smart-microbreak`） | `session/event`（`turn/start` / `tool/call` / `tool/result` / `turn/end`） | **dsh-go 原生专注状态条 + 手机端控制面板** |

## 快速安装

### 一键全自动安装（Windows PowerShell，推荐）

自动安装共享核心到 `~/.smart-microbreak/core/`，并自动检测安装本机已有的 Antigravity / Claude Code / Codex / Pi / DSH 适配器（严格无损合并已有配置，不覆盖现有 Hook）：

```powershell
irm https://raw.githubusercontent.com/UnknownObject777/smart-microbreak/main/install.ps1 | iex
```

### 按需指定宿主或卸载

```powershell
git clone https://github.com/UnknownObject777/smart-microbreak.git
cd smart-microbreak

.\install.ps1 -Target all                     # 全部五端
.\install.ps1 -Target claude,codex,pi,dsh     # 仅指定宿主
.\install.ps1 -Target claude -Uninstall       # 无损卸载（保留其它 Hook）
```

### 各端独立接入说明

- **Antigravity**：安装器自动部署到 `~/.gemini/config/plugins/smart-microbreak/`，下一轮对话自动加载。
- **Claude Code**：
  - 安装器自动无损合并 Hook 到 `~/.claude/settings.json`（保留 Orca 等已有 Hook）并写入 `~/.claude/skills/smart-microbreak/SKILL.md`；
  - 也可作为原生 Marketplace 插件安装：`/plugin marketplace add UnknownObject777/smart-microbreak`。
- **Codex**：
  - 安装器自动合并 `~/.codex/hooks.json`（不改动 `~/.codex/config.toml` 的 `notify`）并安装 `~/.codex/skills/smart-microbreak/`（含 `agents/openai.yaml`）；
  - 仓库根目录同时自带 `.codex-plugin/plugin.json` 与 `.agents/plugins/marketplace.json`。
- **Pi（派 / OMP）**：安装器自动复制到 `~/.pi/agent/extensions/smart-microbreak.ts`，在 Pi 中执行 `/reload` 后即可使用 `/microbreak` 命令。
- **DSH（dsh-go）**：安装器已把完整 Cordis 插件包释放到 `~/.smart-microbreak/adapters/dsh/`，在 DSH 终端执行一次注册即可在 App 中显示专注状态条与控制面板：
  ```bash
  dsh plugin --profile desktop add ~/.smart-microbreak/adapters/dsh
  # 手机本机 / Web 远程 profile：
  dsh plugin --profile web add ~/.smart-microbreak/adapters/dsh
  ```

## 常用 CLI 与预设

```powershell
$CLI = "$env:USERPROFILE\.smart-microbreak\core\scripts\microbreak_cli.py"

python "$CLI" status                        # 查看实时专注进度、活跃 Agent、会议免打扰与传感状态
python "$CLI" report --days 7               # 查看最近 7 天专注与微休息报告
python "$CLI" test --type break             # 测试 AI 思考窗口休息提醒（支持 break / recall / flow）
python "$CLI" snooze 30                     # 勿扰暂停 30 分钟（snooze off 恢复）
python "$CLI" config preset demo            # 预设：balanced | gentle | strict | demo
python "$CLI" screenpipe guide              # 查看 screenpipe 增强联动指南
python "$CLI" doctor                        # 环境与五端适配器自检
```

| 预设 | AI 思考阈值 | 重型任务阈值 | 冷却间隔 | 心流专注上限 | 中文语音 | 适用场景 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `balanced`（默认） | 20s | 10s | 10 min | 45 min | 开（召回仅提示音） | 日常多 Agent 协同开发 |
| `gentle` | 30s | 15s | 15 min | 50 min | 关 | 安静办公环境 / 低打扰 |
| `strict` | 15s | 8s | 5 min | 30 min | 开（含召回） | 护眼与肩颈重点防护 |
| `demo` | 8s | 5s | 30s | 2 min | 开 | 安装后快速体验效果 |

## 目录结构

```text
smart-microbreak/
├── plugin.json                      # Antigravity 插件清单
├── hooks.json                       # Antigravity 生命周期 Hook
├── .claude-plugin/                  # Claude Code 插件 & Marketplace 清单
├── hooks/hooks.json                 # Claude Code 生命周期 Hook
├── .codex-plugin/ & .agents/plugins/# Codex 插件 & Marketplace 清单
├── adapters/
│   ├── codex/                       # Codex hooks.json 模板 & openai.yaml
│   ├── pi/                          # Pi (派) & OMP TypeScript 扩展 (/microbreak)
│   └── dsh/                         # DSH (dsh-go) 原生 Cordis 插件包 + 状态条/面板 + Node 测试
├── skills/smart-microbreak/SKILL.md # 五端通用 Agent 对话技能
├── scripts/                         # 共享 Python 零依赖核心引擎、多端安装器与测试套件
├── install.ps1                      # Windows 一键多端安装/卸载脚本
├── CONTRIBUTING.md                  # 架构协议与「威力加强版」二次开发指南
└── .github/workflows/ci.yml         # Python (Win+Ubuntu) + Node DSH 双栈 CI
```

## License

[MIT](LICENSE) © 2026 UnknownObject777 — 自由使用、修改、二次创作你的威力加强版！

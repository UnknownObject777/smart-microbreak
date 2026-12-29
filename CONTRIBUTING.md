# 架构协议与「威力加强版」二次开发指南

欢迎一起折腾 `Smart Micro-Break`！无论你是想给新 Agent 工具写适配器、移植 macOS/Linux 传感，还是打造带悬浮灵动岛 / 桌宠 / 智能家居联动的「威力加强版」，这份文档能帮你在 5 分钟内摸清全部扩展点。

## 一、核心状态契约（单写者隔离设计）

所有运行期文件统一放在 `~/.smart-microbreak/`（可通过环境变量 `SMART_MICROBREAK_DATA_DIR` 重定向，方便测试或隔离实例）：

| 文件 | 唯一写者 | 读者 | 作用 |
| :--- | :--- | :--- | :--- |
| `agent_state.json` | `scripts/hook_handler.py` | `microbreak_daemon.py` / `microbreak_cli.py` | 记录所有活跃 Agent 会话的实时阶段与工具名 |
| `daemon_state.json` | `scripts/microbreak_daemon.py` | `microbreak_cli.py` / DSH / 第三方桌面 UI | 每 2 秒发布的实时遥测快照（专注秒数、心流状态、会议免打扰、screenpipe） |
| `stats.json` | `scripts/microbreak_daemon.py` | `microbreak_cli.py` / 仪表盘扩展 | 最近 30 天专注时长、微休息与召回事件日志 |
| `config.json` | `microbreak_cli.py` / DSH 面板 / 你的设置页 | `microbreak_daemon.py`（1 秒热重载） | 阈值、预设、静默时段、通知通道与传感白名单 |

**设计要点**：单写者隔离彻底避免了跨进程读写锁冲突；任何外部 UI（系统托盘、Electron/Tauri 悬浮窗、Web 仪表盘、手机端 App）只需要**只读 `daemon_state.json` 和 `stats.json`**，并写 `config.json` 即可实现双向联动。

## 二、5 分钟接入一个新 AI Agent 宿主

只要你的目标工具支持在生命周期节点执行 shell 命令（或能用任意语言向子进程 `stdin` 写 JSON），就能直接接入共享守护进程：

```bash
# 1. 开始思考 / 提交 Prompt
echo '{"session_id":"my-sess-1","prompt":"refactor auth"}' | \
  python ~/.smart-microbreak/core/scripts/hook_handler.py --source my-agent --event thinking_start

# 2. 开始执行工具（可选：若工具名在 WAIT_USER_TOOLS 内会自动进入等待用户态）
echo '{"session_id":"my-sess-1","tool_name":"bash","tool_input":{"command":"pytest"}}' | \
  python ~/.smart-microbreak/core/scripts/hook_handler.py --source my-agent --event tool_start

# 3. 等待用户授权 / 回答问题（暂停 AI 窗口计时，避免误催）
echo '{"session_id":"my-sess-1"}' | \
  python ~/.smart-microbreak/core/scripts/hook_handler.py --source my-agent --event waiting_user

# 4. 工具执行结束，回到推理阶段
echo '{"session_id":"my-sess-1"}' | \
  python ~/.smart-microbreak/core/scripts/hook_handler.py --source my-agent --event tool_end

# 5. 回合完成（自动触发回调召回与有效微休息疲劳抵扣）
echo '{"session_id":"my-sess-1","reason":"NO_TOOL_CALL"}' | \
  python ~/.smart-microbreak/core/scripts/hook_handler.py --source my-agent --event stop
```

如果需要自定义通知标题中的宿主展示名，在 [`scripts/common.py`](scripts/common.py) 的 `AGENT_DISPLAY_NAMES` 字典中加一行即可。

## 三、主要模块扩展点

- **新增系统传感（macOS / Linux / 摄像头坐姿 / 手环 HRV）**：扩展 [`scripts/sensors.py`](scripts/sensors.py) 中的 `get_idle_seconds()`、`get_foreground_window()`、`detect_meeting()` 或新增 Sensor 类并在 `microbreak_daemon.py` 的 `step()` 注入。
- **新增通知与硬件通道（Home Assistant / 桌面屏 / 灵动岛 / 桌宠）**：在 [`scripts/notifier.py`](scripts/notifier.py) 的 `dispatch_notification()` 中增加新通道分发（务必保持异步/非阻塞，不拖慢 1s 主循环）。
- **自定义心流与休息策略**：核心状态机 [`MicroBreakEngine.step()`](scripts/microbreak_daemon.py) 是纯确定性函数（时钟、配置、传感器快照、通知回调全部可注入），改完直接跑单元测试即可验证边界条件。

## 四、本地运行全部测试

```bash
# Python 核心 + 五端事件归一化 + 无损安装器测试
python scripts/test_microbreak.py

# DSH (dsh-go) Cordis 插件单元测试
node --test adapters/dsh/test/plugin.test.js

# Pi (派) TypeScript 扩展语法检查（Node 22+）
node --experimental-strip-types -e "import('./adapters/pi/smart-microbreak.ts').then(m => console.log(typeof m.default))"
```

## 五、分享你的威力加强版

- 直接 Fork 后大改架构也可以，完全遵循 MIT 协议；
- 欢迎在 GitHub Issue / PR 中提交你的改进，或者分享你的「威力加强版」链接，我们很乐意收录到 README 的社区衍生列表中！

# Smart Micro-Break for Pi (派) & OMP

将 [smart-microbreak.ts](./smart-microbreak.ts) 安装到 `~/.pi/agent/extensions/smart-microbreak.ts` 并在 Pi 中执行 `/reload` 即可生效。

## 功能

- 自动监听 `session_start`、`before_agent_start`、`agent_start`、`tool_call`、`tool_execution_start`、`tool_execution_end`、`tool_approval_requested`、`agent_settled` / `agent_end`，全部非阻塞上报至共享守护进程 `~/.smart-microbreak/`。
- 在 Pi TUI 内注册原生命令 `/microbreak`：
  - `/microbreak status` — 查看实时专注进度与会议免打扰状态
  - `/microbreak report` — 查看最近 7 天微休息报告
  - `/microbreak test break` / `recall` / `flow` — 立刻测试通知效果
  - `/microbreak snooze 30` / `snooze off` — 临时暂停或恢复提醒
  - `/microbreak preset demo` / `balanced` / `gentle` — 一键切换预设

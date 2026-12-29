# Smart Micro-Break for DSH / dsh-go (`dsh-smart-microbreak`)

DeepSeek Harness（DSH）与 `dsh-go` App 的原生 Cordis 插件包：
- 监听 DSH `session/event`（`turn/start`、`user/message`、`tool/call`、`tool/result`、`turn/end`）并上报至共享守护进程 `~/.smart-microbreak/`，支持 AI 思考窗口微休息提醒与任务完成召回。
- 在 `dsh-go` App 输入框上方提供**实时专注状态条**（`composer.strip`），点击即可弹出**原生微休息控制面板**（`panels`：查看今日专注/微休息/召回指标、进度条、会议免打扰状态，并支持手机端一键暂停 30 分钟、恢复提醒、测试弹窗或切换体验档）。

## 安装到 DSH / dsh-go

```bash
# DSH 桌面端 profile
dsh plugin --profile desktop add /绝对路径/smart-microbreak/adapters/dsh

# dsh-go 手机本机 / Web 远程 profile
dsh plugin --profile web add /绝对路径/smart-microbreak/adapters/dsh
```

## 运行插件单元测试

```bash
cd adapters/dsh
npm test
```

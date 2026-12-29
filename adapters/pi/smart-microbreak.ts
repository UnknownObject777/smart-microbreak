/**
 * Smart Micro-Break Extension for Pi Coding Agent (派) & OMP
 *
 * Bridges Pi/OMP agent lifecycle events into the shared Smart Micro-Break
 * daemon (~/.smart-microbreak/) without blocking the TUI, and registers
 * the `/microbreak` slash command for live status, reports, tests, and snooze.
 *
 * Zero external package imports — works directly in both Pi and OMP.
 * Install: copy to ~/.pi/agent/extensions/smart-microbreak.ts and run `/reload`.
 */

import { execFile, spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

const IS_WIN = process.platform === "win32";
const HOOK_TIMEOUT_MS = 4000;

interface PendingEvent {
  eventName: string;
  payload: Record<string, unknown>;
}

function resolveCoreScriptsDir(): string | null {
  const envDir = process.env.SMART_MICROBREAK_SCRIPTS_DIR;
  const home = homedir();
  const candidates = [
    envDir || "",
    join(home, ".smart-microbreak", "core", "scripts"),
    join(home, ".gemini", "config", "plugins", "smart-microbreak", "scripts"),
  ].filter(Boolean);

  for (const dir of candidates) {
    if (existsSync(join(dir, "hook_handler.py"))) {
      return dir;
    }
  }
  return null;
}

function resolvePythonExecutable(): string {
  if (process.env.SMART_MICROBREAK_PYTHON && existsSync(process.env.SMART_MICROBREAK_PYTHON)) {
    return process.env.SMART_MICROBREAK_PYTHON;
  }
  if (!IS_WIN) return "python3";

  const condaPrefix = process.env.CONDA_PREFIX;
  if (condaPrefix && existsSync(join(condaPrefix, "python.exe"))) {
    return join(condaPrefix, "python.exe");
  }
  const envTxt = join(homedir(), ".conda", "environments.txt");
  if (existsSync(envTxt)) {
    try {
      for (const line of readFileSync(envTxt, "utf8").split(/\r?\n/)) {
        const cand = join(line.trim(), "python.exe");
        if (line.trim() && existsSync(cand)) return cand;
      }
    } catch {
      // fall through
    }
  }
  return "python";
}

function resolveHookCommand(scriptsDir: string, eventName: string): { cmd: string; args: string[]; shell: boolean } {
  if (IS_WIN) {
    const cmdWrapper = join(scriptsDir, "run_hook.cmd");
    if (existsSync(cmdWrapper)) {
      return {
        cmd: "cmd.exe",
        args: ["/c", cmdWrapper, "--source", "pi", "--event", eventName],
        shell: false,
      };
    }
  } else {
    const shWrapper = join(scriptsDir, "run_hook.sh");
    if (existsSync(shWrapper)) {
      return {
        cmd: "sh",
        args: [shWrapper, "--source", "pi", "--event", eventName],
        shell: false,
      };
    }
  }
  return {
    cmd: resolvePythonExecutable(),
    args: [join(scriptsDir, "hook_handler.py"), "--source", "pi", "--event", eventName],
    shell: false,
  };
}

let cachedSessionId = `pi-${process.pid}`;
let activeDispatch = false;
let pendingDispatch: PendingEvent | null = null;

function updateSessionId(ctx: unknown): void {
  const mgr = (ctx as { sessionManager?: { getSessionId?: () => unknown } } | null)?.sessionManager;
  const sid = mgr?.getSessionId?.();
  if (typeof sid === "string" && sid.trim()) {
    cachedSessionId = sid.trim();
  }
}

function enqueueEvent(eventName: string, extra: Record<string, unknown> = {}): void {
  pendingDispatch = {
    eventName,
    payload: {
      source: "pi",
      session_id: cachedSessionId,
      hook_event_name: eventName,
      ...extra,
    },
  };
  drainQueue();
}

function drainQueue(): void {
  if (activeDispatch || !pendingDispatch) return;
  const next = pendingDispatch;
  pendingDispatch = null;
  activeDispatch = true;
  dispatchOnce(next)
    .catch(() => {})
    .finally(() => {
      activeDispatch = false;
      drainQueue();
    });
}

function dispatchOnce(item: PendingEvent): Promise<void> {
  return new Promise((resolve) => {
    const scriptsDir = resolveCoreScriptsDir();
    if (!scriptsDir) {
      resolve();
      return;
    }
    const { cmd, args, shell } = resolveHookCommand(scriptsDir, item.eventName);
    let settled = false;
    const done = () => {
      if (!settled) {
        settled = true;
        resolve();
      }
    };

    try {
      const child = spawn(cmd, args, {
        cwd: scriptsDir,
        shell,
        windowsHide: true,
        stdio: ["pipe", "ignore", "ignore"],
        env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
      });
      const timer = setTimeout(() => {
        try {
          child.kill();
        } catch {
          // ignore
        }
        done();
      }, HOOK_TIMEOUT_MS);
      if (typeof timer.unref === "function") timer.unref();

      child.on("error", () => {
        clearTimeout(timer);
        done();
      });
      child.on("close", () => {
        clearTimeout(timer);
        done();
      });
      child.stdin?.on("error", () => {});
      child.stdin?.end(JSON.stringify(item.payload), "utf8");
    } catch {
      done();
    }
  });
}

function runCliCommand(cliArgs: string[]): Promise<string> {
  return new Promise((resolve) => {
    const scriptsDir = resolveCoreScriptsDir();
    if (!scriptsDir) {
      resolve("未找到 Smart Micro-Break 核心脚本，请先运行 install.ps1 安装核心。");
      return;
    }
    const cliPath = join(scriptsDir, "microbreak_cli.py");
    const py = resolvePythonExecutable();
    execFile(
      py,
      [cliPath, ...cliArgs],
      {
        cwd: scriptsDir,
        windowsHide: true,
        timeout: 10000,
        env: { ...process.env, PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8" },
      },
      (err, stdout, stderr) => {
        const out = (stdout || "").trim();
        const errOut = (stderr || "").trim();
        if (err && !out) {
          resolve(`执行失败: ${errOut || err.message}`);
          return;
        }
        resolve(out || errOut || "已完成。");
      },
    );
  });
}

export default function smartMicroBreakExtension(pi: any): void {
  const ownerPid = process.env.SMART_MICROBREAK_PI_OWNED;
  const selfPid = String(process.pid);
  if (ownerPid && ownerPid !== selfPid) return;
  process.env.SMART_MICROBREAK_PI_OWNED = selfPid;

  // ── Lifecycle Hooks (Mode A & Mode B integration) ─────────────────────────
  pi.on("session_start", (event: any, ctx: any) => {
    updateSessionId(ctx);
    if (event?.reason === "reload") return;
    enqueueEvent("session_start");
  });

  pi.on("before_agent_start", (event: any, ctx: any) => {
    updateSessionId(ctx);
    enqueueEvent("before_agent_start", { prompt: event?.prompt ?? "" });
  });

  let agentSettledSupported = false;
  let agentEndReported = false;
  let pendingEndTimer: ReturnType<typeof setTimeout> | null = null;
  let pendingEndCtx: { isIdle?: () => boolean } | null = null;
  let recheckDelayMs = 25;

  const clearPendingEnd = () => {
    if (pendingEndTimer !== null) clearTimeout(pendingEndTimer);
    pendingEndTimer = null;
    pendingEndCtx = null;
  };

  const emitAgentEndOnce = () => {
    if (agentEndReported) return;
    agentEndReported = true;
    enqueueEvent("agent_end");
  };

  const recheckIdle = () => {
    pendingEndTimer = null;
    const ctx = pendingEndCtx;
    if (!ctx || agentSettledSupported || agentEndReported) {
      pendingEndCtx = null;
      return;
    }
    try {
      if (typeof ctx.isIdle === "function" && ctx.isIdle()) {
        pendingEndCtx = null;
        emitAgentEndOnce();
        return;
      }
    } catch {
      pendingEndCtx = null;
      return;
    }
    pendingEndTimer = setTimeout(recheckIdle, recheckDelayMs);
    if (typeof pendingEndTimer.unref === "function") pendingEndTimer.unref();
    recheckDelayMs = Math.min(recheckDelayMs * 2, 250);
  };

  pi.on("agent_start", (_event: any, ctx: any) => {
    updateSessionId(ctx);
    clearPendingEnd();
    agentEndReported = false;
    enqueueEvent("agent_start");
  });

  pi.on("tool_call", (event: any, ctx: any) => {
    updateSessionId(ctx);
    enqueueEvent("tool_call", {
      tool_name: event?.toolName ?? "",
      tool_input: event?.input ?? {},
    });
  });

  pi.on("tool_execution_start", (event: any, ctx: any) => {
    updateSessionId(ctx);
    enqueueEvent("tool_execution_start", {
      tool_name: event?.toolName ?? "",
      tool_input: event?.args ?? {},
    });
  });

  pi.on("tool_execution_end", (event: any, ctx: any) => {
    updateSessionId(ctx);
    enqueueEvent("tool_execution_end", {
      tool_name: event?.toolName ?? "",
    });
  });

  pi.on("tool_approval_requested", (event: any, ctx: any) => {
    updateSessionId(ctx);
    enqueueEvent("tool_approval_requested", {
      tool_name: event?.toolName ?? "",
    });
  });

  pi.on("tool_approval_resolved", (event: any, ctx: any) => {
    updateSessionId(ctx);
    enqueueEvent("tool_approval_resolved", {
      tool_name: event?.toolName ?? "",
    });
  });

  pi.on("agent_settled", (_event: any, ctx: any) => {
    updateSessionId(ctx);
    agentSettledSupported = true;
    clearPendingEnd();
    emitAgentEndOnce();
  });

  pi.on("agent_end", (event: any, ctx: any) => {
    updateSessionId(ctx);
    if (event?.willContinue === true) {
      clearPendingEnd();
      return;
    }
    if (agentSettledSupported) return;
    if (!ctx || typeof ctx.isIdle !== "function") {
      emitAgentEndOnce();
      return;
    }
    clearPendingEnd();
    recheckDelayMs = 25;
    pendingEndCtx = ctx;
    pendingEndTimer = setTimeout(recheckIdle, 0);
    if (typeof pendingEndTimer.unref === "function") pendingEndTimer.unref();
  });

  // ── Slash Command: /microbreak ────────────────────────────────────────────
  if (typeof pi.registerCommand === "function") {
    pi.registerCommand("microbreak", {
      description: "Smart Micro-Break 智能微休息控制（status / report / test / snooze / preset / doctor）",
      getArgumentCompletions: (prefix: string) => {
        const opts = [
          { value: "status", label: "status — 查看实时专注与心流状态" },
          { value: "report", label: "report — 查看近期专注与微休息报告" },
          { value: "test break", label: "test break — 测试 AI 思考窗口提醒" },
          { value: "test recall", label: "test recall — 测试任务完成召回" },
          { value: "test flow", label: "test flow — 测试心流断点提醒" },
          { value: "snooze 30", label: "snooze 30 — 暂停提醒 30 分钟" },
          { value: "snooze off", label: "snooze off — 恢复提醒" },
          { value: "preset demo", label: "preset demo — 切到快速体验档" },
          { value: "preset balanced", label: "preset balanced — 恢复日常均衡档" },
          { value: "preset gentle", label: "preset gentle — 静音温和档" },
          { value: "doctor", label: "doctor — 环境与多端适配器自检" },
        ];
        const p = (prefix || "").trim().toLowerCase();
        const filtered = p ? opts.filter((o) => o.value.startsWith(p)) : opts;
        return filtered.length > 0 ? filtered : null;
      },
      handler: async (args: string, ctx: any) => {
        const tokens = (args || "").trim().split(/\s+/).filter(Boolean);
        let cliArgs: string[];
        if (tokens.length === 0 || tokens[0] === "status") {
          cliArgs = ["status"];
        } else if (tokens[0] === "report") {
          cliArgs = ["report", "--days", tokens[1] || "7"];
        } else if (tokens[0] === "test") {
          cliArgs = ["test", "--type", tokens[1] || "break"];
        } else if (tokens[0] === "snooze") {
          cliArgs = ["snooze", tokens[1] || "30"];
        } else if (tokens[0] === "preset") {
          cliArgs = ["config", "preset", tokens[1] || "balanced"];
        } else if (tokens[0] === "doctor") {
          cliArgs = ["doctor"];
        } else {
          cliArgs = tokens;
        }
        const output = await runCliCommand(cliArgs);
        ctx?.ui?.notify?.(output, "info");
      },
    });
  }
}

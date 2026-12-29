// Bridge between DSH Cordis sessions and the shared Smart Micro-Break daemon (~/.smart-microbreak/).
import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = dirname(fileURLToPath(import.meta.url))
const IS_WIN = process.platform === 'win32'

export function resolveDataDir(override) {
  if (override) return override
  if (process.env.SMART_MICROBREAK_DATA_DIR) return process.env.SMART_MICROBREAK_DATA_DIR
  return join(homedir(), '.smart-microbreak')
}

export function resolveCoreScriptsDir(override) {
  const candidates = [
    override || '',
    process.env.SMART_MICROBREAK_SCRIPTS_DIR || '',
    join(homedir(), '.smart-microbreak', 'core', 'scripts'),
    join(homedir(), '.gemini', 'config', 'plugins', 'smart-microbreak', 'scripts'),
    join(__dirname, '..', '..', '..', 'scripts'),
  ].filter(Boolean)
  for (const dir of candidates) {
    if (existsSync(join(dir, 'hook_handler.py'))) return dir
  }
  return null
}

function readJsonSafe(filePath, fallback) {
  try {
    if (!existsSync(filePath)) return fallback
    const raw = readFileSync(filePath, 'utf8')
    return raw.trim() ? JSON.parse(raw) : fallback
  } catch {
    return fallback
  }
}

function atomicWriteJson(filePath, data) {
  mkdirSync(dirname(filePath), { recursive: true })
  const tmp = `${filePath}.${process.pid}.${Date.now()}.tmp`
  writeFileSync(tmp, JSON.stringify(data, null, 2), 'utf8')
  renameSync(tmp, filePath)
}

export function todayKey(nowMs = Date.now()) {
  const d = new Date(nowMs)
  const p = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

export function readSnapshot(dataDir, nowMs = Date.now()) {
  const dir = resolveDataDir(dataDir)
  const daemonState = readJsonSafe(join(dir, 'daemon_state.json'), {})
  const config = readJsonSafe(join(dir, 'config.json'), {})
  const stats = readJsonSafe(join(dir, 'stats.json'), { days: {} })
  const agentState = readJsonSafe(join(dir, 'agent_state.json'), {})
  const today = todayKey(nowMs)
  const dayStats = (stats.days && stats.days[today]) || {}

  const nowSec = nowMs / 1000
  const staleDaemon = !daemonState.updated_at || (nowSec - Number(daemonState.updated_at)) > 30
  const focusSeconds = staleDaemon ? 0 : Number(daemonState.focus_seconds || 0)
  const focusLimitSec = Number(
    (config.flow_protection && config.flow_protection.focus_limit_sec) ||
      daemonState.focus_limit_sec ||
      2700,
  )
  const snoozeUntil = Number(config.snooze_until || 0)
  const snoozeRemainingSec = Math.max(0, snoozeUntil - nowSec)

  return {
    daemonOnline: !staleDaemon,
    enabled: config.enabled !== false,
    focusSeconds,
    focusLimitSec,
    flowState: staleDaemon ? 'stopped' : String(daemonState.flow_state || 'tracking'),
    snoozeRemainingSec,
    inMeeting: Boolean(daemonState.meeting && daemonState.meeting.in_meeting),
    meetingReason: String((daemonState.meeting && daemonState.meeting.reason) || ''),
    screenpipeConnected: Boolean(daemonState.screenpipe && daemonState.screenpipe.available),
    agentSummary: String(daemonState.agent_summary || 'idle'),
    lastSource: String(agentState.last_source || 'dsh'),
    demoMode: Number((config.agent_window && config.agent_window.thinking_threshold_sec) || 20) <= 10,
    today: {
      activeSeconds: Number(dayStats.active_seconds || 0),
      agentWindowBreaks: Number(dayStats.agent_window_breaks || 0),
      microbreaksCredited: Number(dayStats.microbreaks_credited || 0),
      recallsSent: Number(dayStats.recalls_sent || 0),
      flowBreaks: Number(dayStats.flow_breaks || 0),
      naturalRests: Number(dayStats.natural_rests || 0),
    },
  }
}

export function setSnooze(dataDir, minutes, nowMs = Date.now()) {
  const dir = resolveDataDir(dataDir)
  const cfgPath = join(dir, 'config.json')
  const cfg = readJsonSafe(cfgPath, {})
  cfg.snooze_until = minutes > 0 ? Math.round((nowMs / 1000) + minutes * 60) : 0
  atomicWriteJson(cfgPath, cfg)
  return cfg.snooze_until
}

export function toggleDemoPreset(dataDir) {
  const dir = resolveDataDir(dataDir)
  const cfgPath = join(dir, 'config.json')
  const cfg = readJsonSafe(cfgPath, {})
  const aw = (cfg.agent_window && typeof cfg.agent_window === 'object') ? cfg.agent_window : {}
  const fp = (cfg.flow_protection && typeof cfg.flow_protection === 'object') ? cfg.flow_protection : {}
  const isDemo = Number(aw.thinking_threshold_sec || 20) <= 10
  if (isDemo) {
    cfg.agent_window = { ...aw, thinking_threshold_sec: 20, turn_busy_threshold_sec: 30, tool_threshold_sec: 15, heavy_tool_threshold_sec: 10, break_cooldown_sec: 600 }
    cfg.flow_protection = { ...fp, focus_limit_sec: 2700, typing_pause_sec: 10 }
  } else {
    cfg.agent_window = { ...aw, thinking_threshold_sec: 8, turn_busy_threshold_sec: 12, tool_threshold_sec: 6, heavy_tool_threshold_sec: 5, break_cooldown_sec: 30 }
    cfg.flow_protection = { ...fp, focus_limit_sec: 120, typing_pause_sec: 5 }
  }
  atomicWriteJson(cfgPath, cfg)
  return !isDemo
}

/** Map a DSH Cordis session/event object to a normalized hook event payload, or null to ignore. */
export function mapDshSessionEvent(session, event) {
  if (!event || typeof event !== 'object') return null
  const evType = String(event.type || '').trim()
  const sessionId = String((session && session.id) || event.sessionId || 'default')
  const data = (event.data && typeof event.data === 'object') ? event.data : {}

  if (evType === 'turn/start' || evType === 'turn.start' || evType === 'user/message' || evType === 'user.message') {
    const text = typeof data.text === 'string' ? data.text : ''
    return { eventName: evType, payload: { source: 'dsh', session_id: sessionId, text } }
  }
  if (evType === 'tool/call' || evType === 'tool.call') {
    const tc = (data.toolCall && typeof data.toolCall === 'object') ? data.toolCall : data
    return {
      eventName: 'tool/call',
      payload: {
        source: 'dsh',
        session_id: sessionId,
        tool_name: String(tc.name || data.name || ''),
        tool_input: tc.arguments ?? tc.args ?? tc.input ?? {},
      },
    }
  }
  if (evType === 'tool/result' || evType === 'tool.result') {
    return {
      eventName: 'tool/result',
      payload: { source: 'dsh', session_id: sessionId, tool_name: String(data.name || '') },
    }
  }
  if (evType === 'assistant/message') {
    return { eventName: 'assistant/message', payload: { source: 'dsh', session_id: sessionId } }
  }
  if (evType === 'turn/end' || evType === 'turn.end') {
    return {
      eventName: 'turn/end',
      payload: {
        source: 'dsh',
        session_id: sessionId,
        reason: String(data.reason || 'NO_TOOL_CALL'),
      },
    }
  }
  return null
}

/** Fire-and-forget dispatch to the shared Python hook_handler.py. */
export function dispatchDshEvent(eventName, payload, scriptsDirOverride) {
  const scriptsDir = resolveCoreScriptsDir(scriptsDirOverride)
  if (!scriptsDir) return false
  try {
    let cmd
    let args
    if (IS_WIN && existsSync(join(scriptsDir, 'run_hook.cmd'))) {
      cmd = 'cmd.exe'
      args = ['/c', join(scriptsDir, 'run_hook.cmd'), '--source', 'dsh', '--event', eventName]
    } else if (!IS_WIN && existsSync(join(scriptsDir, 'run_hook.sh'))) {
      cmd = 'sh'
      args = [join(scriptsDir, 'run_hook.sh'), '--source', 'dsh', '--event', eventName]
    } else {
      cmd = IS_WIN ? 'python' : 'python3'
      args = [join(scriptsDir, 'hook_handler.py'), '--source', 'dsh', '--event', eventName]
    }
    const child = spawn(cmd, args, {
      cwd: scriptsDir,
      windowsHide: true,
      stdio: ['pipe', 'ignore', 'ignore'],
      env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
    })
    child.on('error', () => {})
    child.stdin?.on('error', () => {})
    child.stdin?.end(JSON.stringify(payload), 'utf8')
    return true
  } catch {
    return false
  }
}

export function triggerTestBreak(scriptsDirOverride) {
  const scriptsDir = resolveCoreScriptsDir(scriptsDirOverride)
  if (!scriptsDir) return false
  try {
    const cli = join(scriptsDir, 'microbreak_cli.py')
    const py = IS_WIN ? 'python' : 'python3'
    const child = spawn(py, [cli, 'test', '--type', 'break'], {
      cwd: scriptsDir,
      windowsHide: true,
      stdio: 'ignore',
      env: { ...process.env, PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
    })
    child.on('error', () => {})
    return true
  } catch {
    return false
  }
}

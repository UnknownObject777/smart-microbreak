// Pure declarative dsh-go native views for Smart Micro-Break (strip + panel).

const WORDS = {
  zh: {
    focusStreak: '连续专注',
    todayFocus: '今日专注',
    microbreaks: '有效微休息',
    recalls: '完成召回',
    progressLabel: '心流护眼进度',
    flowState: '心流状态',
    meetingDnd: '会议免打扰',
    screenpipe: 'Screenpipe',
    activeAgent: '当前活跃 Agent',
    daemon: '监控守护',
    online: '运行中',
    offline: '未连接（请在电脑端启动守护进程）',
    states: {
      tracking: '专注累计中',
      armed: '待提醒（等待自然断点）',
      cooldown: '提醒冷却中',
      stopped: '未监控',
    },
    meetingOn: '会议中（已静默）',
    meetingOff: '未在会议中',
    spOn: '已连接增强传感',
    spOff: '原生模式（未启动）',
    snooze30: '暂停 30 分钟',
    resume: '恢复提醒',
    testBreak: '测试微休息提醒',
    toggleDemo: '切换体验/日常档',
    toastSnoozed: '已暂停微休息提醒 30 分钟',
    toastResumed: '已恢复智能微休息提醒',
    toastTest: '已发送一次微休息测试提醒',
    toastDemoOn: '已切到体验档（思考 8s / 专注 2分）',
    toastDemoOff: '已恢复日常均衡档（思考 20s / 专注 45分）',
  },
  en: {
    focusStreak: 'Focus Streak',
    todayFocus: 'Today Active',
    microbreaks: 'Micro-Breaks',
    recalls: 'Recalls',
    progressLabel: 'Flow Limit Progress',
    flowState: 'Flow State',
    meetingDnd: 'Meeting DND',
    screenpipe: 'Screenpipe',
    activeAgent: 'Active Agent',
    daemon: 'Monitor Daemon',
    online: 'Online',
    offline: 'Offline (start daemon on host)',
    states: {
      tracking: 'Tracking focus',
      armed: 'Armed (waiting breakpoint)',
      cooldown: 'Cooldown',
      stopped: 'Stopped',
    },
    meetingOn: 'In meeting (muted)',
    meetingOff: 'Not in meeting',
    spOn: 'Connected',
    spOff: 'Native mode',
    snooze30: 'Snooze 30m',
    resume: 'Resume',
    testBreak: 'Test Break Alert',
    toggleDemo: 'Toggle Demo/Balanced',
    toastSnoozed: 'Snoozed micro-break alerts for 30m',
    toastResumed: 'Resumed Smart Micro-Break alerts',
    toastTest: 'Sent test micro-break notification',
    toastDemoOn: 'Switched to Demo preset (8s / 2m)',
    toastDemoOff: 'Switched to Balanced preset (20s / 45m)',
  },
}

export function words(locale) {
  return typeof locale === 'string' && locale.toLowerCase().startsWith('en') ? WORDS.en : WORDS.zh
}

export function fmtMinutes(seconds, locale) {
  const en = typeof locale === 'string' && locale.toLowerCase().startsWith('en')
  const mins = Math.max(0, Math.round(Number(seconds || 0) / 60))
  if (mins >= 60) {
    const h = Math.floor(mins / 60)
    const m = mins % 60
    return en ? `${h}h ${m}m` : `${h}小时${m}分`
  }
  return en ? `${mins}m` : `${mins}分钟`
}

/** Declarative panel view (structure only, data bound via { $: 'data.*' }). */
export function microbreakView(_scope, caps) {
  const w = words(caps?.locale)
  return {
    type: 'stack',
    children: [
      {
        type: 'row',
        children: [
          { type: 'metric', label: w.todayFocus, value: { $: 'data.todayFocus' }, tone: 'info' },
          { type: 'metric', label: w.microbreaks, value: { $: 'data.microbreaks' }, tone: 'good' },
          { type: 'metric', label: w.recalls, value: { $: 'data.recalls' } },
        ],
      },
      {
        type: 'progress',
        shape: 'bar',
        value: { $: 'data.focusPercent' },
        label: { $: 'data.progressLabel' },
      },
      {
        type: 'keyValue',
        items: [
          [w.daemon, { $: 'data.daemonText' }],
          [w.flowState, { $: 'data.flowStateText' }],
          [w.meetingDnd, { $: 'data.meetingText' }],
          [w.screenpipe, { $: 'data.screenpipeText' }],
          [w.activeAgent, { $: 'data.agentSummary' }],
        ],
      },
      {
        type: 'actions',
        items: [
          { label: w.snooze30, icon: 'pause', action: 'snooze30' },
          { label: w.resume, icon: 'play', action: 'resume' },
          { label: w.testBreak, icon: 'bell', action: 'testBreak' },
          { label: w.toggleDemo, icon: 'sparkle', action: 'toggleDemo' },
        ],
      },
    ],
  }
}

/** Data model pushed to the panel feed. */
export function microbreakData(snap, locale) {
  const w = words(locale)
  const limit = Math.max(60, Number(snap.focusLimitSec || 2700))
  const pct = Math.min(100, Math.max(0, Math.round((Number(snap.focusSeconds || 0) / limit) * 100)))
  const flowLabel = w.states[snap.flowState] || snap.flowState
  const snoozeSuffix = snap.snoozeRemainingSec > 0 ? ` (${fmtMinutes(snap.snoozeRemainingSec, locale)})` : ''
  return {
    todayFocus: fmtMinutes(snap.today.activeSeconds, locale),
    microbreaks: String(snap.today.microbreaksCredited + snap.today.naturalRests),
    recalls: String(snap.today.recallsSent),
    focusPercent: pct,
    progressLabel: `${w.progressLabel} · ${fmtMinutes(snap.focusSeconds, locale)} / ${fmtMinutes(limit, locale)}`,
    daemonText: snap.daemonOnline ? w.online : w.offline,
    flowStateText: `${flowLabel}${snoozeSuffix}`,
    meetingText: snap.inMeeting ? `${w.meetingOn}${snap.meetingReason ? ' · ' + snap.meetingReason : ''}` : w.meetingOff,
    screenpipeText: snap.screenpipeConnected ? w.spOn : w.spOff,
    agentSummary: snap.agentSummary || 'idle',
  }
}

/** Status-strip line above the composer (strictly <= 24 chars). */
export function stripData(snap, locale) {
  const en = typeof locale === 'string' && locale.toLowerCase().startsWith('en')
  if (snap.snoozeRemainingSec > 0) {
    const m = Math.max(1, Math.round(snap.snoozeRemainingSec / 60))
    return { text: en ? `Snoozed ${m}m` : `微休息暂停 ${m}分`, icon: 'pause', tone: 'muted' }
  }
  if (snap.inMeeting) {
    return { text: en ? 'Meeting DND' : '会议免打扰', icon: 'mic', tone: 'info' }
  }
  const curM = Math.round(Number(snap.focusSeconds || 0) / 60)
  const limM = Math.max(1, Math.round(Number(snap.focusLimitSec || 2700) / 60))
  if (snap.flowState === 'armed') {
    return { text: en ? `Break ready (${curM}m)` : `待休息 · 已专注 ${curM}分`, icon: 'reminder', tone: 'warn' }
  }
  if (!snap.daemonOnline) {
    return { text: en ? 'Micro-Break idle' : '微休息待机', icon: 'clock', tone: 'muted' }
  }
  return { text: en ? `Focus ${curM}/${limM}m` : `专注 ${curM}/${limM}分`, icon: 'clock' }
}

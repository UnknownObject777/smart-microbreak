// dsh-smart-microbreak: Cordis host plugin for DSH & dsh-go native app.
import {
  dispatchDshEvent,
  mapDshSessionEvent,
  readSnapshot,
  setSnooze,
  toggleDemoPreset,
  triggerTestBreak,
} from './bridge.js'
import { microbreakData, microbreakView, stripData, words } from './view.js'

export const name = 'dsh-smart-microbreak'

/**
 * @param {any} ctx Cordis context
 * @param {{ dataDir?: string, scriptsDir?: string, pollMs?: number, onEvent?: (ev: {eventName: string, payload: any}) => void }} [options]
 */
export function apply(ctx, options = {}) {
  const listeners = new Set()
  const dataDir = options.dataDir
  const scriptsDir = options.scriptsDir
  const pollMs = Number(options.pollMs || 2500)

  const notifyListeners = () => {
    for (const push of listeners) push()
  }

  const forward = (mapped) => {
    if (!mapped) return
    if (typeof options.onEvent === 'function') {
      options.onEvent(mapped)
    } else {
      dispatchDshEvent(mapped.eventName, mapped.payload, scriptsDir)
    }
    notifyListeners()
  }

  ctx.on('session/event', (session, event) => {
    forward(mapDshSessionEvent(session, event))
  })

  ctx.on('session/disposed', (session) => {
    const sid = String((session && session.id) || 'default')
    forward({ eventName: 'session/disposed', payload: { source: 'dsh', session_id: sid } })
  })

  let timer = null
  const ensurePolling = () => {
    if (timer !== null || listeners.size === 0 || pollMs <= 0) return
    timer = setInterval(notifyListeners, pollMs)
    if (typeof timer.unref === 'function') timer.unref()
  }
  const maybeStopPolling = () => {
    if (timer !== null && listeners.size === 0) {
      clearInterval(timer)
      timer = null
    }
  }

  ctx.effect(() => () => {
    listeners.clear()
    if (timer !== null) {
      clearInterval(timer)
      timer = null
    }
  })

  const watch = (push) => {
    push()
    listeners.add(push)
    ensurePolling()
    return () => {
      listeners.delete(push)
      maybeStopPolling()
    }
  }

  ctx.inject(['dshGo'], (ctx) => {
    ctx.dshGo.strip('focus', (_scope, emit, caps) =>
      watch(() => emit(stripData(readSnapshot(dataDir), caps?.locale))),
    )

    ctx.dshGo.panel('microbreak', {
      view: (scope, caps) => microbreakView(scope, caps),
      data: (_scope, emit, caps) =>
        watch(() => emit(microbreakData(readSnapshot(dataDir), caps?.locale))),
      actions: {
        snooze30: (_scope, event) => {
          setSnooze(dataDir, 30)
          notifyListeners()
          return [{ type: 'toast', text: words(event?.locale).toastSnoozed }]
        },
        resume: (_scope, event) => {
          setSnooze(dataDir, 0)
          notifyListeners()
          return [{ type: 'toast', text: words(event?.locale).toastResumed }]
        },
        testBreak: (_scope, event) => {
          triggerTestBreak(scriptsDir)
          return [{ type: 'toast', text: words(event?.locale).toastTest }]
        },
        toggleDemo: (_scope, event) => {
          const demoOn = toggleDemoPreset(dataDir)
          notifyListeners()
          const w = words(event?.locale)
          return [{ type: 'toast', text: demoOn ? w.toastDemoOn : w.toastDemoOff }]
        },
      },
    })
  })
}

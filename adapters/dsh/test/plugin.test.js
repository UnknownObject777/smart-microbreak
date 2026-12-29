import assert from 'node:assert/strict'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

import { apply, name } from '../lib/index.js'
import { mapDshSessionEvent, readSnapshot } from '../lib/bridge.js'
import { microbreakData, microbreakView, stripData } from '../lib/view.js'

const __dirname = dirname(fileURLToPath(import.meta.url))
const PKG_DIR = join(__dirname, '..')

function createMockCtx() {
  const events = new Map()
  const disposers = []
  const strips = new Map()
  const panels = new Map()

  const ctx = {
    on(eventName, fn) {
      if (!events.has(eventName)) events.set(eventName, [])
      events.get(eventName).push(fn)
    },
    effect(fn) {
      disposers.push(fn())
    },
    inject(deps, fn) {
      if (deps.includes('dshGo')) {
        fn({
          dshGo: {
            strip(id, handler) {
              strips.set(id, handler)
            },
            panel(id, spec) {
              panels.set(id, spec)
            },
          },
        })
      }
    },
    emit(eventName, ...args) {
      for (const fn of events.get(eventName) || []) fn(...args)
    },
    dispose() {
      while (disposers.length) disposers.pop()()
    },
    strips,
    panels,
  }
  return ctx
}

test('package.json manifest and plugin name conform to dsh-go v1 spec', () => {
  const pkg = JSON.parse(readFileSync(join(PKG_DIR, 'package.json'), 'utf8'))
  assert.equal(name, 'dsh-smart-microbreak')
  assert.equal(pkg.name, 'dsh-smart-microbreak')
  assert.equal(pkg.dsh.bundle.patch, './cordis.patch.yml')
  assert.equal(pkg.dshGo.v, 1)
  assert.equal(pkg.dshGo.contributes['composer.strip'][0].id, 'focus')
  assert.equal(pkg.dshGo.contributes.panels[0].id, 'microbreak')
})

test('Cordis session/event lifecycle maps cleanly and feeds dsh-go strip/panel/actions', () => {
  const dir = mkdtempSync(join(tmpdir(), 'dsh-mb-'))
  try {
    const nowSec = Date.now() / 1000
    writeFileSync(
      join(dir, 'daemon_state.json'),
      JSON.stringify({
        updated_at: nowSec,
        focus_seconds: 1500,
        focus_limit_sec: 2700,
        flow_state: 'tracking',
        meeting: { in_meeting: false, reason: '' },
        screenpipe: { available: false },
        agent_summary: 'DSH: thinking',
      }),
    )

    const ctx = createMockCtx()
    const captured = []
    apply(ctx, { dataDir: dir, pollMs: 0, onEvent: (ev) => captured.push(ev) })

    const session = { id: 'sess-42' }
    ctx.emit('session/event', session, { type: 'turn/start', data: {} })
    ctx.emit('session/event', session, {
      type: 'tool/call',
      data: { name: 'bash', arguments: { command: 'pytest' } },
    })
    ctx.emit('session/event', session, { type: 'tool/result', data: { name: 'bash' } })
    ctx.emit('session/event', session, { type: 'turn/end', data: { reason: 'NO_TOOL_CALL' } })

    assert.deepEqual(
      captured.map((c) => c.eventName),
      ['turn/start', 'tool/call', 'tool/result', 'turn/end'],
    )
    assert.equal(captured[1].payload.tool_name, 'bash')
    assert.equal(captured[1].payload.source, 'dsh')

    // Verify strip view stays <= 24 chars
    const emittedStrip = []
    const stopStrip = ctx.strips.get('focus')({}, (v) => emittedStrip.push(v), { locale: 'zh-CN' })
    assert.ok(emittedStrip.length >= 1)
    assert.ok(emittedStrip[0].text.length <= 24, `strip text too long: ${emittedStrip[0].text}`)
    stopStrip()

    // Verify panel view is lossless JSON under 32 KiB
    const panel = ctx.panels.get('microbreak')
    const viewJson = JSON.stringify(panel.view({ sessionId: 'sess-42' }, { locale: 'zh-CN' }))
    assert.ok(Buffer.byteLength(viewJson, 'utf8') < 32 * 1024)

    // Verify interactive actions update config.json
    const snoozeRes = panel.actions.snooze30({}, { locale: 'zh-CN' })
    assert.equal(snoozeRes[0].type, 'toast')
    assert.ok(readSnapshot(dir).snoozeRemainingSec > 1500)

    const resumeRes = panel.actions.resume({}, { locale: 'zh-CN' })
    assert.equal(resumeRes[0].type, 'toast')
    assert.equal(readSnapshot(dir).snoozeRemainingSec, 0)

    const demoRes = panel.actions.toggleDemo({}, { locale: 'zh-CN' })
    assert.equal(demoRes[0].type, 'toast')
    assert.equal(readSnapshot(dir).demoMode, true)

    ctx.dispose()
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('stripData respects 24-char limit across all states in zh and en', () => {
  const cases = [
    { daemonOnline: true, focusSeconds: 1200, focusLimitSec: 2700, flowState: 'tracking', snoozeRemainingSec: 0, inMeeting: false },
    { daemonOnline: true, focusSeconds: 2800, focusLimitSec: 2700, flowState: 'armed', snoozeRemainingSec: 0, inMeeting: false },
    { daemonOnline: true, focusSeconds: 1200, focusLimitSec: 2700, flowState: 'tracking', snoozeRemainingSec: 1800, inMeeting: false },
    { daemonOnline: true, focusSeconds: 1200, focusLimitSec: 2700, flowState: 'tracking', snoozeRemainingSec: 0, inMeeting: true },
    { daemonOnline: false, focusSeconds: 0, focusLimitSec: 2700, flowState: 'stopped', snoozeRemainingSec: 0, inMeeting: false },
  ]
  for (const snap of cases) {
    for (const locale of ['zh-CN', 'en-US']) {
      const strip = stripData(snap, locale)
      assert.ok(strip.text.length > 0 && strip.text.length <= 24, `${locale}: ${strip.text}`)
    }
  }
  assert.equal(mapDshSessionEvent({ id: 's1' }, { type: 'unknown/foo' }), null)
  assert.ok(microbreakView({}, { locale: 'en-US' }).type === 'stack')
  assert.equal(microbreakData({ ...cases[0], today: { activeSeconds: 3600, microbreaksCredited: 2, naturalRests: 1, recallsSent: 4 } }, 'en-US').microbreaks, '3')
})

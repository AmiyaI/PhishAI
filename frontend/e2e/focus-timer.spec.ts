// The focus timer in a real browser: in both themes at 390 and 1280 pixels (the four looks) and
// in Firefox (its own project, playwright.config.ts). Time is the page's own clock, moved with
// Playwright's fake clock (which keeps running, so times are checked within a few seconds), so a
// 25 minute phase takes no time to test.
//
// With FOCUS_SHOTS=<folder> it also saves a screenshot of each state, for the design references
// (kept outside the repository).
import { expect, test, type Locator, type Page } from '@playwright/test'
import { focusKeys } from '../src/focus/storage.ts'
import { DANA, expectAccessible, expectNoHorizontalOverflow, learner, mockApi, signIn } from './support.ts'

const KEYS = focusKeys(DANA.sub)
const START = new Date('2026-11-20T09:00:00Z')
const MINUTE = 60_000

// The fake clock belongs to the whole browser context: a second tab shares it (installing it again would set it back).
test.beforeEach(async ({ page }) => {
  await page.clock.install({ time: START })
  await signIn(page)
  await mockApi(page)
})

/** Watches the page's audio: every AudioContext it makes, every level a fade is aimed at, and every resume, suspend and close asked for. Installed before the page loads. */
function spyOnAudio() {
  const log = { contexts: [] as AudioContext[], targets: [] as number[], resumes: [] as boolean[], suspends: 0, closes: 0 }
  Object.assign(window, { audioLog: log })
  const Native = window.AudioContext
  // Sound is on by default, so the reward sounds make a context of their own at the first press ('interactive'); only the focus sound's ('playback') is watched here.
  window.AudioContext = class extends Native {
    constructor(options?: AudioContextOptions) {
      super(options)
      if (options?.latencyHint === 'playback') log.contexts.push(this)
    }
  }
  // Every resume, and whether it came inside a press (browsers only start audio from one).
  const resume: (this: AudioContext) => Promise<void> = Reflect.get(AudioContext.prototype, 'resume')
  AudioContext.prototype.resume = function (this: AudioContext) {
    if (log.contexts.includes(this)) log.resumes.push(navigator.userActivation.isActive)
    return resume.call(this)
  }
  const suspend: (this: AudioContext) => Promise<void> = Reflect.get(AudioContext.prototype, 'suspend')
  AudioContext.prototype.suspend = function (this: AudioContext) {
    if (log.contexts.includes(this)) log.suspends += 1
    return suspend.call(this)
  }
  const close: (this: AudioContext) => Promise<void> = Reflect.get(AudioContext.prototype, 'close')
  AudioContext.prototype.close = function (this: AudioContext) {
    if (log.contexts.includes(this)) log.closes += 1
    return close.call(this)
  }
  const aim: (this: AudioParam, target: number, start: number, constant: number) => AudioParam = Reflect.get(AudioParam.prototype, 'setTargetAtTime')
  AudioParam.prototype.setTargetAtTime = function (target: number, start: number, constant: number) {
    log.targets.push(target)
    return aim.call(this, target, start, constant)
  }
}
type AudioLog = { contexts: AudioContext[]; targets: number[]; resumes: boolean[]; suspends: number; closes: number }
const states = (page: Page) => page.evaluate(() => (window as unknown as { audioLog: AudioLog }).audioLog.contexts.map((context) => context.state))
const aimed = (page: Page) => page.evaluate(() => (window as unknown as { audioLog: AudioLog }).audioLog.targets)
const calls = (page: Page) => page.evaluate(() => ({ resumes: (window as unknown as { audioLog: AudioLog }).audioLog.resumes, suspends: (window as unknown as { audioLog: AudioLog }).audioLog.suspends, closes: (window as unknown as { audioLog: AudioLog }).audioLog.closes }))

/**
 * Whether this browser can take an AudioContext to running here (a press makes one): not on a machine without a sound device, as in
 * CI's Firefox. The answer is one of two things the probe SAW: a context that ran after a press, or one that stayed suspended after
 * a press. A probe that could not see either (no press arrived, the API is missing) is not "no device": it fails the test.
 */
const devices = new Map<string, boolean>()
async function audioDevice(page: Page): Promise<boolean> {
  const name = page.context().browser()?.browserType().name() ?? ''
  const known = devices.get(name)
  if (known !== undefined) return known
  // In a context of its own: no fake clock, and nothing of the page under test is counted.
  const browser = page.context().browser()
  if (!browser) throw new Error('The audio device probe needs the browser.')
  const probeContext = await browser.newContext()
  const probe = await probeContext.newPage()
  await probe.setContent('<!doctype html><body style="margin:0;height:100vh"></body>')
  // The listener is in place before the press, then the press, then what it found.
  await probe.evaluate(() => {
    Object.assign(window, {
      probed: new Promise<{ pressed: boolean; state: string }>((resolve) => {
        addEventListener(
          'click',
          () => {
            try {
              const context = new AudioContext()
              void context.resume().catch(() => undefined)
              setTimeout(() => {
                const state = context.state
                void context.close().catch(() => undefined)
                resolve({ pressed: true, state })
              }, 1500)
            } catch {
              resolve({ pressed: true, state: 'unsupported' })
            }
          },
          { once: true },
        )
      }),
    })
  })
  await probe.mouse.click(2, 2)
  const found = await Promise.race([
    probe.evaluate(() => (window as unknown as { probed: Promise<{ pressed: boolean; state: string }> }).probed),
    new Promise<{ pressed: boolean; state: string }>((resolve) =>
      setTimeout(() => {
        resolve({ pressed: false, state: 'timeout' })
      }, 6000),
    ),
  ])
  await probeContext.close()
  if (!found.pressed) throw new Error('The audio device probe got no answer, so whether this browser has a sound device is unknown.')
  if (found.state !== 'running' && found.state !== 'suspended') throw new Error(`The audio device probe saw a context in state "${found.state}": whether this browser has a sound device is unknown.`)
  const ok = found.state === 'running'
  console.log(`Audio device probe in ${name}: ${ok ? 'a context runs after a press' : 'a context stays suspended after a press (no sound device)'}`)
  devices.set(name, ok)
  return ok
}

type Audio = 'playing' | 'asleep' | 'closed'

/**
 * Lets the page's clock run in small steps until the audio is as expected (it sleeps after its fade, by a timer of the page).
 * With a sound device the context's own state is checked. Without one (CI's Firefox cannot take a context to running) what remains
 * a fact of the lifecycle is checked by the calls the page makes: a resume inside a press to play, a suspend asked for after the
 * fade to sleep (`since` is how many were asked for before), a close asked for on closing.
 */
async function expectAudio(page: Page, expected: Audio, since = 0) {
  const device = await audioDevice(page)
  await expect
    .poll(async () => {
      await pass(page, 500)
      const made = await states(page)
      const asked = await calls(page)
      if (device) return made.join() === { playing: 'running', asleep: 'suspended', closed: 'closed' }[expected]
      if (expected === 'playing') return made.length === 1 && asked.resumes.includes(true)
      if (expected === 'asleep') return asked.suspends > since
      return asked.closes > 0
    })
    .toBe(true)
}
const suspended = async (page: Page) => (await calls(page)).suspends

async function shot(page: Page, name: string) {
  const out = process.env.FOCUS_SHOTS
  if (!out) return
  await page.screenshot({ path: `${out}/${test.info().project.name}-${name}.png` })
}

async function open(page: Page, path = '/app/analyze'): Promise<{ dock: Locator; panel: Locator }> {
  await page.goto(path)
  const dock = page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer/ })
  await expect(dock).toBeVisible()
  await dock.click()
  const panel = page.getByRole('region', { name: 'Focus timer' })
  await expect(panel).toBeVisible()
  return { dock, panel }
}

/**
 * Lets the page's own ticks catch up with the clock: the next tick is set only after the page has rendered the last one, so a jump of
 * the clock is followed by a few short steps, each after a real pause, which let the page find a phase that ended.
 */
async function catchUp(page: Page) {
  for (let step = 0; step < 3; step++) {
    await page.waitForTimeout(60)
    await page.clock.runFor(1100)
  }
}

/**
 * Moves the page's clock on: it jumps (the timers due fire once, at the new time), then the page's ticks catch up. Stepping a long
 * time through every tick would need the page to render between each, which a fake clock does not wait for.
 */
async function pass(page: Page, ms: number) {
  await page.clock.fastForward(ms)
  await catchUp(page)
}

/** The clock jumps (a sleep): the page's next ticks find what ended. */
async function jump(page: Page, ms: number | string) {
  await page.clock.fastForward(ms)
  await catchUp(page)
}

test.describe('the focus timer', () => {
  test('sits in the header, opens beside the page, fits the screen and passes the accessibility checks', async ({ page }) => {
    const { panel } = await open(page)
    await expect(panel.getByRole('timer', { name: 'Time left' })).toHaveText('25:00')
    await shot(page, 'panel-ready')
    const box = await panel.boundingBox()
    const viewport = page.viewportSize()
    expect(box).not.toBeNull()
    expect(box?.x ?? -1).toBeGreaterThanOrEqual(0)
    expect((box?.x ?? 0) + (box?.width ?? 0)).toBeLessThanOrEqual(viewport?.width ?? 0)
    await expectNoHorizontalOverflow(page)
    await expectAccessible(page)
    // Never a dialog: the page behind stays usable.
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.locator('main')).not.toHaveAttribute('inert', /.*/)
  })

  test('is fully usable by keyboard, with a visible focus ring, and Escape returns to its control', async ({ page }) => {
    await page.goto('/app/analyze')
    const dock = page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer/ })
    await dock.focus()
    await page.keyboard.press('Enter')
    const panel = page.getByRole('region', { name: 'Focus timer' })
    await expect(panel).toBeVisible()
    // The panel follows its control in the tab order: the next stops are inside it.
    await page.keyboard.press('Tab')
    await expect(panel.getByRole('button', { name: 'Close focus timer' })).toBeFocused()
    await page.keyboard.press('Tab')
    const start = panel.getByRole('button', { name: 'Start' })
    await expect(start).toBeFocused()
    expect(await start.evaluate((element) => getComputedStyle(element).outlineStyle)).not.toBe('none')
    await page.keyboard.press('Space')
    await expect(dock).toHaveAttribute('data-focus-dock', 'running')
    await page.keyboard.press('Escape')
    await expect(panel).toHaveCount(0)
    await expect(dock).toBeFocused()
  })

  test('runs by the clock: the bar and the tab title show the time left, and a reload finds its place', async ({ page }) => {
    const { dock, panel } = await open(page)
    await panel.getByRole('button', { name: 'Start' }).click()
    await expect(dock).toHaveAttribute('data-focus-dock', 'running')
    await pass(page, 10 * MINUTE)
    await expect(panel.getByRole('timer', { name: 'Time left' })).toHaveText(/^1[45]:\d\d$/)
    await expect(dock).toContainText(/1[45]:\d\d/)
    await expect(page).toHaveTitle(/^1[45]:\d\d Focus · Analyze · PhishAI$/)
    await shot(page, 'panel-running')
    await page.keyboard.press('Escape')
    await shot(page, 'bar-running')
    // A reload mid phase: the same place, found from the stored end time, not restarted.
    await page.reload()
    const again = page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer/ })
    await expect(again).toHaveAttribute('data-focus-dock', 'running')
    await expect(again).toContainText(/1[45]:\d\d/)
    await expect(page).toHaveTitle(/^1[45]:\d\d Focus · Analyze · PhishAI$/)
  })

  test('hands over to a break by itself, says so politely, and asks for nothing', async ({ page }) => {
    const { dock, panel } = await open(page)
    await panel.getByRole('button', { name: 'Start' }).click()
    // The press is shown first: the clock moves on only after that.
    await expect(dock).toHaveAttribute('data-focus-dock', 'running')
    await pass(page, 25 * MINUTE + 2000)
    await expect(dock).toHaveAttribute('data-focus-dock', 'running')
    await expect(dock).toHaveAccessibleName(/^Focus timer, Short break, /)
    const status = page.locator('[data-focus-status]')
    await expect(status).toHaveAttribute('aria-live', 'polite')
    await expect(status).toHaveText('Focus done. Short break started, 5 minutes.')
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page).toHaveTitle(/ Short break · /)
    await shot(page, 'panel-break')
    // The break ends: the next focus block waits for Start.
    await pass(page, 5 * MINUTE)
    await expect(dock).toHaveAttribute('data-focus-dock', 'ready')
    await expect(status).toHaveText('Break over. Focus is ready, 25 minutes. Press Start when you are.')
  })

  test('a long break follows the fourth focus block, and a laptop that slept for hours finds the same place', async ({ page }) => {
    const { dock, panel } = await open(page)
    await panel.getByRole('button', { name: 'Start' }).click()
    await expect(dock).toHaveAttribute('data-focus-dock', 'running')
    for (let block = 1; block < 4; block++) {
      await pass(page, 30 * MINUTE + 1000)
      await expect(dock).toHaveAttribute('data-focus-dock', 'ready')
      await panel.getByRole('button', { name: 'Start' }).click()
      await expect(dock).toHaveAttribute('data-focus-dock', 'running')
    }
    await pass(page, 25 * MINUTE + 2000)
    await expect(panel.getByText('Long break', { exact: true }).first()).toBeVisible()
    // Slept through the long break and more: the clock jumps, the next block waits.
    await jump(page, '04:00:00')
    await expect(page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer/ })).toHaveAttribute('data-focus-dock', 'ready')
    await expect(panel.getByText('Block 1 of 4')).toBeVisible()
  })

  test('two tabs are independent: each has a timer of its own, and a press in one does not change the other', async ({ page, context }) => {
    const { dock, panel } = await open(page)
    const other = await context.newPage()
    await mockApi(other)
    await other.goto('/app/progress')
    const otherDock = other.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer/ })
    await expect(otherDock).toHaveAttribute('data-focus-dock', 'ready')
    await expect(panel.getByText(/This timer runs in this tab\./)).toBeVisible()
    await panel.getByRole('button', { name: 'Start' }).click()
    await expect(dock).toHaveAttribute('data-focus-dock', 'running')
    await pass(page, 3 * MINUTE)
    // The other tab, which shares nothing with it, is where it was.
    await expect(otherDock).toHaveAttribute('data-focus-dock', 'ready')
    await expect(otherDock).toHaveAccessibleName('Focus timer, Focus ready, 25:00')
    await expect(other).not.toHaveTitle(/^\d\d:\d\d/)
    // Each runs its own: this one pauses, the other starts, and neither changes the other.
    await otherDock.click()
    const otherPanel = other.getByRole('region', { name: 'Focus timer' })
    await otherPanel.getByRole('button', { name: 'Start' }).click()
    await expect(otherDock).toHaveAttribute('data-focus-dock', 'running')
    await panel.getByRole('button', { name: 'Pause' }).click()
    await expect(dock).toHaveAttribute('data-focus-dock', 'paused')
    await expect(otherDock).toHaveAttribute('data-focus-dock', 'running')
    // A reload brings back this tab's own timer, not the other's.
    await page.reload()
    const again = page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer/ })
    await expect(again).toHaveAttribute('data-focus-dock', 'paused')
    await expect(otherDock).toHaveAttribute('data-focus-dock', 'running')
    // The timer is in this tab's storage and in no shared one; the preferences are the shared part.
    const stored = (target: Page) => target.evaluate((key) => ({ session: window.sessionStorage.getItem(key) !== null, local: window.localStorage.getItem(key) !== null }), KEYS.timer)
    expect(await stored(page)).toEqual({ session: true, local: false })
    await again.click()
    const panelAgain = page.getByRole('region', { name: 'Focus timer' })
    await panelAgain.getByText('Lengths').click()
    await panelAgain.getByLabel('Short break', { exact: true }).fill('9')
    await panelAgain.getByLabel('Short break', { exact: true }).blur()
    await expect.poll(() => other.evaluate((key) => window.localStorage.getItem(key), KEYS.length.short)).toBe('9')
    // The other tab, open and shown, has it in its own panel as it is stored, with no look in between.
    await otherPanel.getByText('Lengths').click()
    await expect(otherPanel.getByLabel('Short break', { exact: true })).toHaveValue('9')
    await otherPanel.getByRole('button', { name: 'Skip to the next phase' }).click()
    await expect(otherPanel.getByRole('timer', { name: 'Time left' })).toHaveText('09:00')
  })

  test('never interrupts a round: the end of a phase leaves the round as it was', async ({ page }) => {
    const fake = learner({ openAnswered: 0 })
    await mockApi(page, { learner: fake })
    await page.goto('/app/round')
    await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
    const dock = page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer/ })
    await dock.click()
    await page.getByRole('region', { name: 'Focus timer' }).getByRole('button', { name: 'Start' }).click()
    await expect(dock).toHaveAttribute('data-focus-dock', 'running')
    await page.keyboard.press('Escape')
    await pass(page, 25 * MINUTE + 2000)
    await expect(dock).toHaveAccessibleName(/Short break/)
    // The round is where it was, focus did not move, nothing opened.
    await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
    await expect(dock).toBeFocused()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(page.getByRole('region', { name: 'Focus timer' })).toHaveCount(0)
    await expect(page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: 'Phishing' })).toBeEnabled()
    await shot(page, 'round-with-break')
  })

  test('focus sound is on by default, makes no audio before a press, keeps an off, and a setting of another learner never reaches this one', async ({ page }) => {
    await page.addInitScript(() => {
      const audio = { made: 0 }
      Object.assign(window, { audioLog: audio })
      const Native = window.AudioContext
      window.AudioContext = class extends Native {
        constructor(options?: AudioContextOptions) {
          super(options)
          // The focus sound's context ('playback'); the reward sounds make theirs ('interactive') at the first press, which is not what is counted here.
          if (options?.latencyHint === 'playback') audio.made += 1
        }
      }
      // Another account's mute, left on this device: it must reach no one else.
      window.localStorage.setItem('phishai-sound:someone-else:focus-ambient', 'off')
      window.localStorage.setItem('phishai-sound:someone-else:sound', 'off')
    })
    const made = () => page.evaluate(() => (window as unknown as { audioLog: { made: number } }).audioLog.made)
    await page.goto('/app/analyze')
    const dock = page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer/ })
    await expect(dock).toBeVisible()
    // On by default, and not a sound of the page's own before the learner's first press.
    await page.waitForTimeout(1000)
    expect(await made()).toBe(0)
    // Another account's entries are removed when this one signs in (the reward sound settings' own cleanup).
    await expect.poll(() => page.evaluate(() => window.localStorage.getItem('phishai-sound:someone-else:focus-ambient'))).toBeNull()
    await dock.click()
    const panel = page.getByRole('region', { name: 'Focus timer' })
    const sound = panel.getByRole('switch', { name: 'Focus sound' })
    await expect(sound).toHaveAttribute('aria-checked', 'true')
    await expect(panel.getByRole('radio', { name: 'Brown noise' })).toBeChecked()
    await shot(page, 'panel-sound-on')
    // A press with no focus phase running makes no focus audio: the press that starts one does.
    await page.waitForTimeout(500)
    expect(await made()).toBe(0)
    await panel.getByRole('button', { name: 'Start' }).click()
    await expect.poll(made).toBeGreaterThan(0)
    // An off is a stored value, and survives a reload.
    await sound.click()
    await expect(sound).toHaveAttribute('aria-checked', 'false')
    expect(await page.evaluate((key) => window.localStorage.getItem(key), KEYS.ambient)).toBe('off')
    await page.reload()
    await page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer/ }).click()
    await expect(page.getByRole('region', { name: 'Focus timer' }).getByRole('switch', { name: 'Focus sound' })).toHaveAttribute('aria-checked', 'false')
  })

  test('with the header’s Sound off the focus sound is silent, its own switch untouched, and the panel says so', async ({ page }) => {
    await page.addInitScript(spyOnAudio)
    const nav = page.getByRole('navigation', { name: 'App' })
    await page.goto('/app/analyze')
    await nav.getByRole('button', { name: 'Sound on, turn off' }).click()
    await nav.getByRole('button', { name: /^Focus timer/ }).click()
    const panel = page.getByRole('region', { name: 'Focus timer' })
    await expect(panel.getByRole('switch', { name: 'Focus sound' })).toHaveAttribute('aria-checked', 'true')
    await expect(panel.getByText(/^Sound is off, so the focus sound and the chime/)).toBeVisible()
    await panel.getByRole('button', { name: 'Start' }).click()
    await pass(page, 3000)
    // A context may exist (the press that muted it found sound on), but nothing runs on it and no bed is aimed at.
    expect(await states(page)).not.toContain('running')
    expect(await aimed(page)).not.toContain(1)
  })

  test('the sound follows the timer through the real controls: in on Start, out and asleep on Pause and Skip, closed on sign out, with the title cleaned up', async ({ page }) => {
    await page.addInitScript(spyOnAudio)
    const device = await audioDevice(page)
    const { panel } = await open(page)
    // On by default, but opening the panel starts no phase: no audio is made, and no level is aimed at.
    await pass(page, 2000)
    expect(await states(page)).toEqual([])
    expect(await aimed(page)).toEqual([])
    await panel.getByRole('button', { name: 'Start' }).click()
    await expectAudio(page, 'playing')
    if (device) expect(await aimed(page)).toContain(1)
    let before = await suspended(page)
    await panel.getByRole('button', { name: 'Pause' }).click()
    await expectAudio(page, 'asleep', before)
    if (device) expect(await aimed(page)).toContain(0)
    await panel.getByRole('button', { name: 'Resume' }).click()
    await expectAudio(page, 'playing')
    before = await suspended(page)
    await panel.getByRole('button', { name: 'Skip to the next phase' }).click()
    await expectAudio(page, 'asleep', before)
    // Back to a running focus phase, then out of the app.
    await panel.getByRole('button', { name: 'Skip to the next phase' }).click()
    await panel.getByRole('button', { name: 'Start' }).click()
    await expectAudio(page, 'playing')
    await expect(page).toHaveTitle(/^\d\d:\d\d Focus · /)
    if (test.info().project.name.startsWith('phone')) {
      await page.keyboard.press('Escape')
      await page.getByRole('button', { name: 'Open menu' }).click()
      await page.getByRole('dialog', { name: 'Menu' }).getByRole('button', { name: 'Sign out' }).click()
    } else {
      await page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: 'Sign out' }).click()
    }
    await expect(page).toHaveURL(/\/$/)
    // Silent: the audio is closed, not only quiet. The title has no timer in it. The learner's focus entries are gone with the session.
    await expectAudio(page, 'closed')
    await expect(page).not.toHaveTitle(/^\d\d:\d\d/)
    expect(await page.evaluate((prefix) => [...Object.keys(window.localStorage), ...Object.keys(window.sessionStorage)].filter((key) => key.startsWith(prefix)), `phishai-sound:${DANA.sub}:`)).toEqual([])
  })

  for (const width of [320, 360]) {
    test(`at ${String(width)} px the bar's controls keep their places and nothing leaves the screen, the bar or the panel: loading, ready, running, paused, break, break paused, closed`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 })
      // The control's chunk is held for a moment, so the placeholder that holds its place is measured too.
      await page.route(/FocusDock-.*\.js/, async (route) => {
        await new Promise((resolve) => setTimeout(resolve, 1200))
        await route.continue()
      })
      await page.goto('/app/progress')
      const nav = page.getByRole('navigation', { name: 'App' })
      await expect(nav.locator('.focus-dock[aria-hidden]')).toBeVisible()
      /** Where each control of the bar (not the panel's) is, in order: its place, rounded to a tenth of a pixel. */
      const places = () =>
        page.evaluate(() => {
          const bar = document.querySelector('nav[aria-label="App"]')?.getBoundingClientRect()
          const controls = [...document.querySelectorAll('nav[aria-label="App"] a, nav[aria-label="App"] button, nav[aria-label="App"] .focus-dock')].filter((element) => element.closest('section') === null)
          const round = (value: number) => Math.round(value * 10) / 10
          return {
            viewport: document.documentElement.clientWidth,
            bar: bar ? { left: round(bar.left), right: round(bar.right), top: round(bar.top), bottom: round(bar.bottom) } : null,
            controls: controls
              .map((element) => ({ name: element.getAttribute('aria-label') ?? element.textContent.trim(), box: element.getBoundingClientRect() }))
              .filter(({ box }) => box.width > 0)
              .map(({ name, box }) => ({ name, left: round(box.left), right: round(box.right), top: round(box.top), bottom: round(box.bottom) })),
          }
        })
      // The page's own font is in before anything is measured (a wordmark that changes width as the font arrives is not the control's doing).
      await page.evaluate(() => document.fonts.ready)
      const placeholder = await places()
      const dock = nav.getByRole('button', { name: /^Focus timer/ })
      await expect(dock).toBeVisible()
      await dock.click()
      const panel = page.getByRole('region', { name: 'Focus timer' })
      // Everything the panel can hold is showing: the sound's choices and the lengths.
      await panel.getByText('Lengths').click()
      await expect(panel.getByRole('radio', { name: 'Soft rain' })).toBeAttached()
      const reference = await places()
      const fits = async (state: string, withPanel = true) => {
        const found = await places()
        expect(found.bar, state).not.toBeNull()
        expect(found.controls.length, `${state}: the bar's controls`).toBe(placeholder.controls.length)
        for (const [index, control] of found.controls.entries()) {
          // Every control is inside the screen and the bar, and is exactly where it was in every other state (the timer's own name changes, so controls are matched by their order).
          expect(control.left, `${state}: ${control.name} left`).toBeGreaterThanOrEqual((found.bar?.left ?? 0) - 1)
          expect(control.right, `${state}: ${control.name} inside the bar`).toBeLessThanOrEqual((found.bar?.right ?? 0) + 1)
          expect(control.right, `${state}: ${control.name} inside the screen`).toBeLessThanOrEqual(found.viewport)
          for (const key of ['left', 'right', 'top', 'bottom'] as const) {
            expect(Math.abs(control[key] - (reference.controls[index]?.[key] ?? NaN)), `${state}: control ${String(index)} (${control.name}) ${key} moved`).toBeLessThanOrEqual(0.5)
          }
        }
        for (const key of ['left', 'right', 'top', 'bottom'] as const) expect(Math.abs((found.bar?.[key] ?? NaN) - (reference.bar?.[key] ?? NaN)), `${state}: the bar's ${key}`).toBeLessThanOrEqual(0.5)
        if (!withPanel) return
        // The panel and everything in it: inside the screen, and nothing cut at the panel's edge.
        const inside = await page.evaluate(() => {
          const section = document.querySelector('section[aria-label="Focus timer"]')
          const box = section?.getBoundingClientRect()
          if (!section || !box) return null
          const clipped = [...section.querySelectorAll('*')]
            .map((element) => ({ name: (element.getAttribute('aria-label') ?? element.textContent.slice(0, 30)).trim(), rect: element.getBoundingClientRect(), hidden: element.closest('details:not([open])') !== null && element.tagName !== 'SUMMARY' }))
            .filter(({ rect, hidden }) => rect.width > 0 && rect.height > 0 && !hidden)
            .filter(({ rect }) => rect.right > box.right + 1 || rect.left < box.left - 1)
            .map(({ name }) => name)
          return { left: box.left, right: box.right, viewport: document.documentElement.clientWidth, overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth, clipped }
        })
        expect(inside, state).not.toBeNull()
        expect(inside?.left ?? -1, `${state}: panel left`).toBeGreaterThanOrEqual(0)
        expect(inside?.right ?? 9999, `${state}: panel right`).toBeLessThanOrEqual(inside?.viewport ?? 0)
        expect(inside?.overflow ?? 1, `${state}: no sideways scroll`).toBeLessThanOrEqual(0)
        expect(inside?.clipped, `${state}: nothing cut at the panel's edge`).toEqual([])
      }
      // The placeholder held the places the loaded control then took.
      for (const [index, control] of placeholder.controls.entries()) {
        for (const key of ['left', 'right', 'top', 'bottom'] as const) {
          expect(Math.abs(control[key] - (reference.controls[index]?.[key] ?? NaN)), `loading: control ${String(index)} ${key} moved when the control loaded`).toBeLessThanOrEqual(0.5)
        }
      }
      await fits('ready')
      if (width === 320) await shot(page, 'panel-320-ready')
      await panel.getByRole('button', { name: 'Start' }).click()
      await expect(dock).toHaveAttribute('data-focus-dock', 'running')
      await fits('running')
      if (width === 320) await shot(page, 'panel-320-running')
      await panel.getByRole('button', { name: 'Pause' }).click()
      await expect(dock).toHaveAttribute('data-focus-dock', 'paused')
      await fits('paused')
      // A break: the focus phase runs out, and the break runs by itself.
      await panel.getByRole('button', { name: 'Resume' }).click()
      await expect(dock).toHaveAttribute('data-focus-dock', 'running')
      await pass(page, 25 * MINUTE + 2000)
      await expect(dock).toHaveAccessibleName(/^Focus timer, Short break, /)
      await fits('break')
      if (width === 320) await shot(page, 'panel-320-break')
      await panel.getByRole('button', { name: 'Pause' }).click()
      await expect(dock).toHaveAccessibleName(/^Focus timer, Short break paused, /)
      await fits('break paused')
      // Closed, with the time still in the control's name.
      await page.keyboard.press('Escape')
      await fits('closed', false)
      await expect(dock).toHaveAccessibleName(/^Focus timer, Short break paused, \d\d:\d\d left$/)
    })
  }

  // The header's sound control is in the bar from 360 px and in the menu under it; the timer shows its time from 420 px (src/styles/focus.css). One width each side of both edges.
  for (const width of [359, 360, 419, 420]) {
    test(`at ${String(width)} px exactly one sound control is shown, the timer shows its time only from 420 px, and the bar holds everything`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 })
      await page.goto('/app/progress')
      const nav = page.getByRole('navigation', { name: 'App' })
      await expect(nav.getByRole('button', { name: /^Focus timer/ })).toBeVisible()
      await page.evaluate(() => document.fonts.ready)
      // Nothing leaves the screen or the bar.
      const fit = await page.evaluate(() => {
        const bar = document.querySelector('nav[aria-label="App"]')?.getBoundingClientRect()
        const controls = [...document.querySelectorAll('nav[aria-label="App"] a, nav[aria-label="App"] button')].map((element) => element.getBoundingClientRect()).filter((box) => box.width > 0)
        return { overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth, viewport: document.documentElement.clientWidth, barRight: bar?.right ?? 0, rights: controls.map((box) => box.right) }
      })
      expect(fit.overflow).toBeLessThanOrEqual(0)
      expect(fit.barRight).toBeLessThanOrEqual(fit.viewport)
      // Inside the bar with room to spare: a control touching the bar's edge is a bar with nothing left for a wider font.
      for (const right of fit.rights) expect(right).toBeLessThanOrEqual(fit.barRight - 4)
      const time = nav.locator('.focus-dock-time')
      if (width < 420) await expect(time).toBeHidden()
      else await expect(time).toBeVisible()
      // The menu is open, so both places are in the page: exactly one of the two controls shows.
      await nav.getByRole('button', { name: 'Open menu' }).click()
      const bar = page.locator('[data-header-sound="bar"]')
      const menu = page.locator('[data-header-sound="menu"]')
      expect([await bar.isVisible(), await menu.isVisible()].filter(Boolean)).toHaveLength(1)
      if (width < 360) await expect(menu).toBeVisible()
      else await expect(bar).toBeVisible()
      // Whichever is shown works: one press mutes, and the other place says the same.
      await (width < 360 ? menu : bar).click()
      await expect(page.getByText('Sound off.', { exact: true })).toBeAttached()
      expect(await page.evaluate((key) => window.localStorage.getItem(key), `phishai-sound:${DANA.sub}:sound`)).toBe('off')
    })
  }

  test('the wrapped sound choices answer the arrow keys like radio buttons, and keep the choice', async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 800 })
    const { panel } = await open(page, '/app/progress')
    const brown = panel.getByRole('radio', { name: 'Brown noise' })
    const pink = panel.getByRole('radio', { name: 'Pink noise' })
    const rain = panel.getByRole('radio', { name: 'Soft rain' })
    await expect(brown).toBeChecked()
    // At 320 px the third choice is on a second line: the keys still go in order, and wrap round.
    expect((await rain.boundingBox())?.y ?? 0).toBeGreaterThan((await brown.boundingBox())?.y ?? 0)
    await brown.focus()
    await page.keyboard.press('ArrowRight')
    await expect(pink).toBeChecked()
    await expect(pink).toBeFocused()
    await page.keyboard.press('ArrowDown')
    await expect(rain).toBeChecked()
    await expect(rain).toBeFocused()
    await page.keyboard.press('ArrowRight')
    await expect(brown).toBeChecked()
    await page.keyboard.press('ArrowLeft')
    await expect(rain).toBeChecked()
    expect(await page.evaluate((key) => window.localStorage.getItem(key), KEYS.kind)).toBe('rain')
  })

  test('the volume fill follows the volume: it ends at the thumb at 0, 50 and 100, in both directions of travel', async ({ page }) => {
    const { panel } = await open(page, '/app/progress')
    const slider = panel.getByRole('slider', { name: /Volume/ })
    const fill = panel.locator('.focus-volume-fill')
    const track = panel.locator('.focus-volume-track')
    const measured = async (value: string) => {
      await slider.fill(value)
      await expect(slider).toHaveValue(value)
      const [filled, whole] = [await fill.boundingBox(), await track.boundingBox()]
      expect(filled).not.toBeNull()
      expect(whole).not.toBeNull()
      // The fill's right edge, from the track's left edge: where the thumb's centre is.
      return (filled?.x ?? 0) + (filled?.width ?? 0) - (whole?.x ?? 0)
    }
    const empty = await measured('0')
    const half = await measured('50')
    const full = await measured('100')
    const [thumbRoom, trackBox] = [await slider.boundingBox(), await track.boundingBox()]
    // At 0 the fill reaches the thumb's centre (half a thumb in); at 100 the track's far end less half a thumb; at 50 it is half way between.
    expect(empty).toBeGreaterThan(8)
    expect(empty).toBeLessThan(13)
    expect(full).toBeGreaterThan((trackBox?.width ?? 0) - 13)
    expect(full).toBeLessThan((trackBox?.width ?? 0) - 8)
    expect(Math.abs(half - (empty + full) / 2)).toBeLessThanOrEqual(1.5)
    expect(thumbRoom?.width ?? 0).toBeGreaterThan(0)
    // And back down: the same places.
    expect(Math.abs((await measured('0')) - empty)).toBeLessThanOrEqual(0.5)
  })

  test('the header does not shift: the control keeps its width while it loads, runs and pauses', async ({ page }) => {
    await page.route(/FocusDock-.*\.js/, async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 1200))
      await route.continue()
    })
    await page.goto('/app/analyze')
    const nav = page.getByRole('navigation', { name: 'App' })
    await expect(nav).toBeVisible()
    // Still loading: the placeholder holds the place.
    await expect(nav.locator('.focus-dock[aria-hidden]')).toBeVisible()
    const width = async () => (await nav.boundingBox())?.width ?? 0
    const loading = await width()
    const dock = nav.getByRole('button', { name: /^Focus timer/ })
    await expect(dock).toBeVisible()
    expect(Math.abs((await width()) - loading)).toBeLessThan(0.5)
    await dock.click()
    const panel = page.getByRole('region', { name: 'Focus timer' })
    await panel.getByRole('button', { name: 'Start' }).click()
    await pass(page, 61 * 1000)
    expect(Math.abs((await width()) - loading)).toBeLessThan(0.5)
    await panel.getByRole('button', { name: 'Pause' }).click()
    expect(Math.abs((await width()) - loading)).toBeLessThan(0.5)
    await panel.getByRole('button', { name: 'Reset the timer to the first focus block' }).click()
    expect(Math.abs((await width()) - loading)).toBeLessThan(0.5)
    // Its accessible name holds the figures it shows (label in name).
    const text = (await dock.textContent())?.trim() ?? ''
    expect(text).toMatch(/^\d\d:\d\d$/)
    expect(await dock.getAttribute('aria-label')).toContain(text)
  })

  test('lengths: adjustable within bounds, and a bad value is refused with the bounds said', async ({ page }) => {
    const { panel } = await open(page)
    await panel.getByText('Lengths').click()
    const focus = panel.getByLabel('Focus', { exact: true })
    await focus.fill('200')
    await expect(panel.getByText('Use 5 to 90.')).toBeVisible()
    await shot(page, 'panel-lengths-error')
    await focus.fill('45')
    await focus.blur()
    await expect(panel.getByRole('timer', { name: 'Time left' })).toHaveText('45:00')
  })

  test('respects reduced motion and forced colours: controls keep their edges and nothing depends on movement', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce', forcedColors: 'active' })
    const { panel } = await open(page)
    await panel.getByRole('button', { name: 'Start' }).click()
    await shot(page, 'panel-forced-colors')
    for (const name of ['Pause', 'Skip to the next phase']) {
      const button = panel.getByRole('button', { name })
      await expect(button).toBeVisible()
      expect(await button.evaluate((element) => getComputedStyle(element).borderTopStyle)).not.toBe('none')
    }
    expect(await panel.evaluate((element) => getComputedStyle(element).borderTopStyle)).not.toBe('none')
  })
})

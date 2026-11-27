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

/** Watches the page's audio: every AudioContext it makes, and every level a fade is aimed at. Installed before the page loads. */
function spyOnAudio() {
  const log = { contexts: [] as AudioContext[], targets: [] as number[], resumes: [] as boolean[] }
  Object.assign(window, { audioLog: log })
  const Native = window.AudioContext
  window.AudioContext = class extends Native {
    constructor(options?: AudioContextOptions) {
      super(options)
      log.contexts.push(this)
    }
  }
  // Every resume, and whether it came inside a press (browsers only start audio from one).
  const resume: (this: AudioContext) => Promise<void> = Reflect.get(AudioContext.prototype, 'resume')
  AudioContext.prototype.resume = function (this: AudioContext) {
    log.resumes.push(navigator.userActivation.isActive)
    return resume.call(this)
  }
  const aim: (this: AudioParam, target: number, start: number, constant: number) => AudioParam = Reflect.get(AudioParam.prototype, 'setTargetAtTime')
  AudioParam.prototype.setTargetAtTime = function (target: number, start: number, constant: number) {
    log.targets.push(target)
    return aim.call(this, target, start, constant)
  }
}
type AudioLog = { contexts: AudioContext[]; targets: number[]; resumes: boolean[] }
const states = (page: Page) => page.evaluate(() => (window as unknown as { audioLog: AudioLog }).audioLog.contexts.map((context) => context.state))
const aimed = (page: Page) => page.evaluate(() => (window as unknown as { audioLog: AudioLog }).audioLog.targets)

const resumed = (page: Page) => page.evaluate(() => (window as unknown as { audioLog: AudioLog }).audioLog.resumes)

/**
 * Lets the page's clock run in small steps until the audio states are what is expected (the audio sleeps after its fade, by a timer of
 * the page). Firefox on a machine without a sound device (CI) cannot take a context to running, so there it is held to what it can do:
 * one context, started by a resume inside a press.
 */
async function expectStates(page: Page, expected: string[]) {
  if (page.context().browser()?.browserType().name() !== 'chromium') {
    await pass(page, 2000)
    const made = await states(page)
    expect(made.length).toBe(expected.length)
    if (expected.includes('running')) expect(await resumed(page)).toContain(true)
    if (expected.includes('closed')) expect(made.every((state) => state === 'closed' || state === 'suspended')).toBe(true)
    return
  }
  await expect
    .poll(async () => {
      await pass(page, 500)
      return states(page)
    })
    .toEqual(expected)
}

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

/** Moves the page's clock on, running the timers that fall due as a page awake would. */
async function pass(page: Page, ms: number) {
  await page.clock.runFor(ms)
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
    const { panel } = await open(page)
    await panel.getByRole('button', { name: 'Start' }).click()
    for (let block = 1; block < 4; block++) {
      await pass(page, 30 * MINUTE + 1000)
      await panel.getByRole('button', { name: 'Start' }).click()
    }
    await pass(page, 25 * MINUTE + 2000)
    await expect(panel.getByText('Long break', { exact: true }).first()).toBeVisible()
    // Slept through the long break and more: the clock jumps, the next block waits.
    await page.clock.fastForward('04:00:00')
    await expect(page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer/ })).toHaveAttribute('data-focus-dock', 'ready')
    await expect(panel.getByText('Block 1 of 4')).toBeVisible()
  })

  test('two tabs are one timer: a press in one is the other, and nothing is counted twice', async ({ page, context }) => {
    const { dock, panel } = await open(page)
    const other = await context.newPage()
    await mockApi(other)
    await other.goto('/app/progress')
    const otherDock = other.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer/ })
    await expect(otherDock).toHaveAttribute('data-focus-dock', 'ready')
    await panel.getByRole('button', { name: 'Start' }).click()
    await expect(dock).toHaveAttribute('data-focus-dock', 'running')
    await expect(otherDock).toHaveAttribute('data-focus-dock', 'running')
    await otherDock.click()
    await other.getByRole('region', { name: 'Focus timer' }).getByRole('button', { name: 'Pause' }).click()
    await expect(dock).toHaveAttribute('data-focus-dock', 'paused')
    // Both tabs derive the same phase change from the same stored state.
    await panel.getByRole('button', { name: 'Resume' }).click()
    await expect(otherDock).toHaveAttribute('data-focus-dock', 'running')
    // The other tab is closed and the phase runs out in this one (a few seconds ago by then, so its chime is due); a tab opened afterwards finds the very same break.
    await other.close()
    await page.clock.fastForward(25 * MINUTE + 2000)
    await expect(dock).toHaveAccessibleName(/^Focus timer, Short break, /, { timeout: 15_000 })
    await expect(page.locator('[data-focus-status]')).toHaveText('Focus done. Short break started, 5 minutes.')
    const late = await context.newPage()
    await mockApi(late)
    await late.goto('/app/progress')
    await expect(late.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer, Short break, / })).toBeVisible({ timeout: 15_000 })
    // One phase change, not two: the stored state is phase 2 (never 3, which two tabs each counting would make), and it is the break both show.
    const read = (target: Page) =>
      target.evaluate((key) => JSON.parse(window.localStorage.getItem(key) ?? 'null') as { seq: number; phase: string; auto: boolean } | null, KEYS.timer)
    expect(await read(page)).toMatchObject({ seq: 2, phase: 'short', auto: true })
    expect(await read(late)).toMatchObject({ seq: 2, phase: 'short' })
    // The chime for it was claimed once. (Two tabs deriving the same end at once, and the claim between them, are tested in useFocusTimer.monotonic.test.tsx and storage.test.ts: the fake clock of a browser context moves its tabs one after the other, which a real clock does not.)
    await expect.poll(() => page.evaluate((key) => window.localStorage.getItem(key), KEYS.notified), { timeout: 15_000 }).toBe('2')
  })

  test('never interrupts a round: the end of a phase leaves the round as it was', async ({ page }) => {
    const fake = learner({ openAnswered: 0 })
    await mockApi(page, { learner: fake })
    await page.goto('/app/round')
    await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
    const dock = page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer/ })
    await dock.click()
    await page.getByRole('region', { name: 'Focus timer' }).getByRole('button', { name: 'Start' }).click()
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

  test('focus sound is off until turned on, and a setting of another learner never reaches this one', async ({ page }) => {
    await page.addInitScript(() => {
      const audio = { made: 0 }
      Object.assign(window, { audioLog: audio })
      const Native = window.AudioContext
      window.AudioContext = class extends Native {
        constructor(options?: AudioContextOptions) {
          super(options)
          audio.made += 1
        }
      }
      window.localStorage.setItem('phishai-sound:someone-else:focus-ambient', 'on')
    })
    const { panel } = await open(page)
    const sound = panel.getByRole('switch', { name: 'Focus sound' })
    await expect(sound).toHaveAttribute('aria-checked', 'false')
    // Another account's entries are removed when this one signs in (the reward sound settings' own cleanup).
    await expect.poll(() => page.evaluate(() => window.localStorage.getItem('phishai-sound:someone-else:focus-ambient'))).toBeNull()
    await panel.getByRole('button', { name: 'Start' }).click()
    await pass(page, 2000)
    expect(await page.evaluate(() => (window as unknown as { audioLog: { made: number } }).audioLog.made)).toBe(0)
    await sound.click()
    await expect(sound).toHaveAttribute('aria-checked', 'true')
    await expect(panel.getByRole('radio', { name: 'Brown noise' })).toBeChecked()
    await shot(page, 'panel-sound-on')
    expect(await page.evaluate((key) => window.localStorage.getItem(key), KEYS.ambient)).toBe('on')
  })

  test('the sound follows the timer through the real controls: in on Start, out and asleep on Pause and Skip, closed on sign out, with the title cleaned up', async ({ page }) => {
    await page.addInitScript(spyOnAudio)
    // Firefox on a machine without a sound device cannot run a context: there the levels the fades aim at are not reached (see expectStates).
    const real = test.info().project.name !== 'firefox-focus-timer'
    const { panel } = await open(page)
    await panel.getByRole('switch', { name: 'Focus sound' }).click()
    // Turned on with no phase running: the audio is made in the press and goes back to sleep, and nothing is aimed at a level.
    await expectStates(page, ['suspended'])
    if (real) expect(await aimed(page)).not.toContain(1)
    await panel.getByRole('button', { name: 'Start' }).click()
    await expectStates(page, ['running'])
    if (real) expect(await aimed(page)).toContain(1)
    await panel.getByRole('button', { name: 'Pause' }).click()
    await expectStates(page, ['suspended'])
    if (real) expect(await aimed(page)).toContain(0)
    await panel.getByRole('button', { name: 'Resume' }).click()
    await expectStates(page, ['running'])
    await panel.getByRole('button', { name: 'Skip to the next phase' }).click()
    await expectStates(page, ['suspended'])
    // Back to a running focus phase, then out of the app.
    await panel.getByRole('button', { name: 'Skip to the next phase' }).click()
    await panel.getByRole('button', { name: 'Start' }).click()
    await expectStates(page, ['running'])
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
    await expectStates(page, ['closed'])
    await expect(page).not.toHaveTitle(/^\d\d:\d\d/)
    expect(await page.evaluate((prefix) => Object.keys(window.localStorage).filter((key) => key.startsWith(prefix)), `phishai-sound:${DANA.sub}:`)).toEqual([])
  })

  test('only one tab sounds: the one pressed in last, and the other falls silent and asleep', async ({ page, context }) => {
    await page.addInitScript(spyOnAudio)
    const { panel } = await open(page)
    await panel.getByRole('switch', { name: 'Focus sound' }).click()
    await panel.getByRole('button', { name: 'Start' }).click()
    await expectStates(page, ['running'])
    const other = await context.newPage()
    await other.addInitScript(spyOnAudio)
    await mockApi(other)
    await other.goto('/app/progress')
    await expect(other.getByRole('navigation', { name: 'App' }).getByRole('button', { name: /^Focus timer, Focus, / })).toBeVisible()
    // The learner is in the other tab and presses there: it takes the sound, this one is silenced.
    const owner = (target: Page) => target.evaluate((key) => window.localStorage.getItem(key), KEYS.owner)
    const here = await owner(page)
    await other.mouse.click(4, 400)
    await expect.poll(() => owner(other)).not.toBe(here)
    const there = await owner(other)
    await expectStates(other, ['running'])
    await expectStates(page, ['suspended'])
    // And back: a press here takes it again.
    await page.mouse.click(4, 400)
    await expect.poll(() => owner(page)).toBe(here)
    expect(there).not.toBe(here)
    await expectStates(page, ['running'])
    await expectStates(other, ['suspended'])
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

// Loads the built site under the Content-Security-Policy from customHttp.yml
// and fails on any violation, so an inline script or style, an eval, or a
// resource from an unlisted origin is caught before it ships.
//
// The policy and its test only additions are in e2e/policy.ts.
import { expect, test } from '@playwright/test'
import { SHIPPED_DEMO_AUDIO_URL, callScenario } from '../src/test/fixtures.ts'
import { parseCsp } from '../scripts/hosting.ts'
import { E2E_API_URL, E2E_AUDIO_ORIGIN } from './env.ts'
import { POOL_AUDIO_URL } from './learner.ts'
import { enforcePolicy, POLICY, violations } from './policy.ts'
import { json, learner, mockApi, signIn } from './support.ts'

/** CSP reports and uncaught errors the browser logs, which also cover reports from before a navigation. */
let browserErrors: string[] = []

test.beforeEach(async ({ page, baseURL }) => {
  if (!baseURL) throw new Error('baseURL is not set.')
  browserErrors = []
  page.on('console', (message) => {
    if (message.type() === 'error' && /Content Security Policy/i.test(message.text())) browserErrors.push(message.text())
  })
  page.on('pageerror', (error) => browserErrors.push(error.message))
  await mockApi(page)
  await signIn(page)
  await enforcePolicy(page, baseURL)
})

test('the public site runs under the deployed policy', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  // The theme bootstrap ran (it sets color-scheme) even though inline script is blocked.
  expect(await page.evaluate(() => document.documentElement.style.colorScheme)).toMatch(/^(light|dark)$/)
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await demo.getByRole('button', { name: 'Phishing' }).click()
  await expect(demo.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await demo.getByRole('tab', { name: 'Phone call' }).click()
  await demo.getByRole('tab', { name: 'Website' }).click()
  await page.getByRole('button', { name: /^Switch to (light|dark) theme$/ }).click()
  expect(await violations(page)).toEqual([])
  await page.goto('/privacy')
  await expect(page.getByRole('heading', { level: 1, name: 'Privacy' })).toBeVisible()
  expect(await violations(page)).toEqual([])
  expect(browserErrors).toEqual([])
})

test('the landing pictures, light and motion render under the deployed policy', async ({ page }) => {
  // The hero art, the envelope and the prism load from the site; the grain is a data: image in
  // the stylesheet; the travelling light is scripted through the Web Animations API.
  await page.goto('/')
  const hero = page.getByRole('region', { name: 'Spot phishing without learning it the hard way' })
  for (const art of ['hero-fish', 'hero-conduits']) {
    const image = hero.locator(`[data-art="${art}"] img:visible`).first()
    await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth)).toBeGreaterThan(0)
  }
  const dark = (await page.evaluate(() => document.documentElement.dataset.theme)) === 'dark'
  if (dark) await expect(hero.locator('.hero-grain')).toHaveCSS('background-image', /^url\("data:image\/png;base64,/)
  // The light travelling the conduits is a Web Animation: transform and opacity only, no style markup.
  await expect.poll(() => hero.locator('.hero-packet:visible').first().evaluate((element) => element.getAnimations().length)).toBeGreaterThan(0)
  await page.getByRole('contentinfo').getByRole('button', { name: 'Pause animations' }).click()
  await expect(hero).toHaveAttribute('data-motion', 'still')
  await page.getByRole('region', { name: 'What PhishAI teaches' }).locator('.trace-panel').scrollIntoViewIfNeeded()
  const prism = page.getByRole('region', { name: 'One message in. Its red flags out.' })
  await prism.locator('.prism-panel').scrollIntoViewIfNeeded()
  // The glass fish from the site itself, and its measured rays: SVG with presentation attributes and class rules only.
  await expect(prism.locator('.prism-object picture img')).toBeVisible()
  await expect(prism.locator('.prism-ray')).toHaveCount(4)
  await page.getByRole('region', { name: 'Ready to test your instincts?' }).scrollIntoViewIfNeeded()
  await page.getByRole('button', { name: /^Switch to (light|dark) theme$/ }).click()
  expect(await violations(page)).toEqual([])
  expect(browserErrors).toEqual([])
})

test('per element styles added at run time reach the element under the policy', async ({ page }) => {
  // A scenario the demo draws after the page loaded: its brand colours are a class whose rule the page adds
  // through the stylesheet object model (src/site/styleClass.ts). The policy governs markup and style
  // elements, not that; this checks it in each engine this suite runs in, on a real element's computed style.
  const reported: string[] = []
  page.on('console', (message) => {
    if (message.text().includes('styleClass')) reported.push(message.text())
  })
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  const message = demo.locator('[data-sim]').first()
  await expect(message).toBeVisible()
  const read = await message.evaluate((element) => ({
    fill: getComputedStyle(element).getPropertyValue('--button-fill').trim(),
    classes: [...element.classList].filter((name) => name.startsWith('s-')).length,
    style: element.getAttribute('style'),
  }))
  expect(read.classes).toBe(1)
  expect(read.style).toBeNull()
  expect(read.fill).toMatch(/^#[0-9a-fA-F]{6}$/)
  const button = await demo.locator('.sim-button').first().evaluate((element) => getComputedStyle(element).backgroundColor)
  expect(button).not.toBe('rgba(0, 0, 0, 0)')
  expect(reported).toEqual([])
  expect(await violations(page)).toEqual([])
  expect(browserErrors).toEqual([])
})

test('company logos and brand colours render under the deployed policy', async ({ page }) => {
  // The shipped demo names real companies: their logos load as a script chunk from the
  // site, and their colours are set through the style property, not inline style markup.
  await mockApi(page, { demo: 'shipped' })
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  for (const [tab, slug] of [['Email', 'paypal'], ['Phone call', 'fedex'], ['Website', 'netflix']] as const) {
    await demo.getByRole('tab', { name: tab }).click()
    await expect(demo.locator(`svg[data-logo="${slug}"] path`).first()).toBeAttached()
  }
  await expect(demo.locator('.sim-button')).toHaveCSS('background-color', 'rgb(229, 9, 20)')
  expect(await violations(page)).toEqual([])
  expect(browserErrors).toEqual([])
})

test('a demo call recording from the site plays under the deployed policy', async ({ page }) => {
  await page.route(`${E2E_API_URL}/v1/demo/scenarios?type=voice`, (route) =>
    json(route, { scenarios: [callScenario('demo-voice-01', SHIPPED_DEMO_AUDIO_URL)] }),
  )
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await demo.getByRole('tab', { name: 'Phone call' }).click()
  const duration = await demo.locator('audio').evaluate(async (audio: HTMLAudioElement) => {
    audio.muted = true
    await audio.play()
    return audio.duration
  })
  expect(duration).toBeGreaterThan(10)
  expect(await violations(page)).toEqual([])
  expect(browserErrors).toEqual([])
})

test('the signed in app runs under the deployed policy, including call audio', async ({ page }) => {
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1, name: /^Level \d+ · / })).toBeVisible()
  await page.getByRole('link', { name: 'Start a round' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
  // The first message is an email: answer it, then the second is a call.
  await page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: 'Phishing' }).click()
  await expect(page.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await page.getByRole('button', { name: 'Next message' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Message 2 of 8' })).toBeVisible()
  await page.getByRole('button', { name: 'Play the call' }).click()
  // The recording is the site's own clip, so media-src 'self' admits it.
  await expect(page.locator('audio')).toHaveAttribute('src', POOL_AUDIO_URL)
  expect(await violations(page)).toEqual([])
  for (const [path, heading] of [
    ['/app', /^Level \d+ · /],
    ['/app/analyze', 'Analyze'],
    ['/app/progress', 'Progress'],
    ['/app/review', 'Review'],
  ] as const) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible()
    expect(await violations(page)).toEqual([])
  }
  expect(browserErrors).toEqual([])
})

test('the reward sounds play under the deployed policy, and no audio starts before a press', async ({ page, isMobile }) => {
  // Synthesised in the page (src/reward/sound): no audio file, so no media-src entry and no change to the policy.
  await page.addInitScript(() => {
    // Sound is on by default: nothing is stored for it here.
    window.localStorage.setItem('phishai-rounds-note', 'seen')
    const audio = { made: [] as boolean[], notes: 0 }
    Object.assign(window, { audioLog: audio })
    const Native = window.AudioContext
    window.AudioContext = class extends Native {
      constructor(options?: AudioContextOptions) {
        super(options)
        audio.made.push(navigator.userActivation.isActive)
      }
      override createOscillator() {
        audio.notes += 1
        return super.createOscillator()
      }
    }
  })
  const fake = learner({ openAnswered: 0 })
  await mockApi(page, { learner: fake })
  await page.goto('/app/round')
  await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
  const log = () => page.evaluate(() => (window as unknown as { audioLog: { made: boolean[]; notes: number } }).audioLog)
  expect(await log()).toEqual({ made: [], notes: 0 })
  const right = page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: fake.answerOf(0) === 'phishing' ? 'Phishing' : 'Legitimate' })
  // On a phone, a tap: its pointerdown grants no activation, so the audio starts on its pointerup.
  if (isMobile) await right.tap()
  else await right.click()
  await expect(page.getByRole('heading', { name: 'Correct' })).toBeVisible()
  // One context, made inside the answer's press: the reward sounds'. The focus sound makes none, as no focus phase runs. The right answer's tick is synthesised once its moment starts.
  await expect.poll(async () => (await log()).notes).toBeGreaterThan(0)
  expect((await log()).made).toEqual([true])
  expect(await violations(page)).toEqual([])
  expect(browserErrors).toEqual([])
})

test('the focus timer and its focus sound run under the deployed policy, and no audio starts before a press', async ({ page }) => {
  // Synthesised in the page (src/focus/ambient.ts): no audio file, a chunk from the site, so no change to the policy.
  await page.addInitScript(() => {
    const audio = { made: [] as boolean[], sources: 0 }
    Object.assign(window, { audioLog: audio })
    const Native = window.AudioContext
    window.AudioContext = class extends Native {
      constructor(options?: AudioContextOptions) {
        super(options)
        audio.made.push(navigator.userActivation.isActive)
      }
      override createBufferSource() {
        audio.sources += 1
        return super.createBufferSource()
      }
    }
  })
  await page.goto('/app/analyze')
  const dock = page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: 'Focus timer' })
  await expect(dock).toBeVisible()
  const log = () => page.evaluate(() => (window as unknown as { audioLog: { made: boolean[]; sources: number } }).audioLog)
  // On by default, and still no audio before a press.
  expect(await log()).toEqual({ made: [], sources: 0 })
  await dock.click()
  const panel = page.getByRole('region', { name: 'Focus timer' })
  await expect(panel).toBeVisible()
  // Opening the panel is a press, but no focus phase runs: the reward sounds' context (on by default) is made, the focus sound's is not.
  expect((await log()).sources).toBe(0)
  const before = (await log()).made.length
  await panel.getByRole('button', { name: 'Start' }).click()
  // Start is the press that makes the focus sound's context (inside it), and the bed's noise starts on it.
  await expect.poll(async () => (await log()).sources).toBeGreaterThan(0)
  expect((await log()).made.length).toBe(before + 1)
  expect((await log()).made.every(Boolean)).toBe(true)
  await panel.getByRole('radio', { name: 'Soft rain' }).check({ force: true })
  await panel.getByRole('button', { name: 'Pause' }).click()
  expect(await violations(page)).toEqual([])
  expect(browserErrors).toEqual([])
})

test('the policy really is enforced: an inline script is blocked and reported', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  const ran = await page.evaluate(() => {
    const script = document.createElement('script')
    script.textContent = 'window.inlineRan = true'
    document.head.append(script)
    return (window as unknown as { inlineRan?: boolean }).inlineRan === true
  })
  expect(ran).toBe(false)
  await expect.poll(async () => (await violations(page)).map((violation) => violation.directive)).toContain('script-src-elem')
})

test('the page pins media to the configured audio origins, not every bucket the header admits', async ({ page }) => {
  // Another bucket in the same region: customHttp.yml admits it, the page's own policy must not.
  const otherBucket = 'https://another-bucket.s3.us-east-1.amazonaws.com/audio/clip.mp3'
  let reached = false
  await page.route(otherBucket, async (route) => {
    reached = true
    await route.abort()
  })
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.locator('head > meta[http-equiv="Content-Security-Policy"]')).toHaveAttribute(
    'content',
    `media-src 'self' ${E2E_AUDIO_ORIGIN}`,
  )
  await page.evaluate((src) => {
    const audio = document.createElement('audio')
    audio.preload = 'auto'
    audio.src = src
    document.body.append(audio)
  }, otherBucket)
  await expect
    .poll(async () => (await violations(page)).filter((violation) => violation.directive === 'media-src').map((violation) => violation.blocked))
    .toEqual([otherBucket])
  expect(reached).toBe(false)
  // The header alone would have allowed it.
  expect(parseCsp(POLICY).get('media-src')).toContain('https://*.s3.us-east-1.amazonaws.com')
})

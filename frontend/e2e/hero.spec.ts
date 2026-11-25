// The landing page's luminous sections in every look the suite runs (dark and
// light, at 390px and 1280px), and the hero at 1440 and on short laptop
// screens: the fish loads first and from the site, the primary action is on
// the first screen, nothing scrolls sideways, the light keeps moving while the
// hero is on screen and stops from the footer control, nothing moves under
// reduced motion, the envelope scene follows the scroll, the prism's rays land
// on its labels, and the text that sits on the light keeps WCAG AA contrast,
// measured on the rendered pixels under it.
import { expect, test, type Locator, type Page } from '@playwright/test'
import { expectAccessible, expectNoHorizontalOverflow, mockApi } from './support.ts'

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

const hero = (page: Page) => page.getByRole('region', { name: 'Spot phishing without learning it the hard way' })

async function fishLoaded(page: Page) {
  const image = hero(page).locator('[data-art="hero-fish"] img')
  await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth)).toBeGreaterThan(0)
  return image
}

/** The default look, the widest desktop, and common laptop screens with little height. */
const HERO_SIZES = [
  null,
  { width: 1440, height: 900 },
  { width: 1366, height: 657 },
  { width: 1280, height: 600 },
  { width: 1280, height: 720 },
  { width: 1440, height: 700 },
  { width: 1536, height: 730 },
] as const

for (const size of HERO_SIZES) {
  test(`the hero leads with the fish and one action on the first screen${size ? ` at ${String(size.width)}x${String(size.height)}` : ''}`, async ({ page, baseURL }, testInfo) => {
    test.skip(size !== null && !testInfo.project.name.startsWith('desktop'), 'The laptop sizes are desktop checks.')
    if (size) await page.setViewportSize(size)
    await page.goto('/')
    const image = await fishLoaded(page)
    await expect(image).toHaveAttribute('fetchpriority', 'high')
    const source = await image.evaluate((element: HTMLImageElement) => element.currentSrc)
    expect(new URL(source).origin).toBe(new URL(baseURL ?? '').origin)
    // Chromium supports AVIF, so it never falls back.
    expect(source).toMatch(/\/hero-fish-\d+-[\w-]+\.avif$/)

    const viewport = page.viewportSize()
    if (!viewport) throw new Error('No viewport.')
    // The one primary action is entirely inside the first screen, and nothing else in the hero competes with it.
    const action = hero(page).getByRole('link', { name: 'Try the demo' })
    await expect(action).toBeVisible()
    const box = await action.boundingBox()
    expect(box && box.y >= 0 && box.y + box.height <= viewport.height).toBe(true)
    // So is the reassurance under it, with room to breathe above the screen's edge (a 4 unit gap).
    const caption = await hero(page).getByText('Free to try. No account needed.').boundingBox()
    expect(caption && caption.y + caption.height <= viewport.height - 16).toBe(true)
    await expect(hero(page).getByRole('link')).toHaveCount(1)
    // The heading sits on two lines from sm up (three on a phone), never more.
    const lines = await hero(page)
      .getByRole('heading', { level: 1 })
      .evaluate((heading) => Math.round(heading.getBoundingClientRect().height / Number.parseFloat(getComputedStyle(heading).lineHeight)))
    expect(lines).toBeLessThanOrEqual(viewport.width < 640 ? 3 : 2)
    await expectNoHorizontalOverflow(page)
  })
}

test('the built shell preloads the landing code and hero pictures on the landing route only, with no request of its own', async ({ page, request }) => {
  // The shell's first script is the fingerprinted theme bootstrap with the route preload appended, ahead of the app.
  const html = await (await request.get('/')).text()
  const scripts = [...html.matchAll(/<script[^>]*src="([^"]+)"/g)].map((match) => match[1])
  expect(scripts[0]).toMatch(/^\/assets\/boot-[\da-f]{8}\.js$/)
  expect(html).not.toContain('/theme-init.js')
  expect(html.indexOf(scripts[0] ?? '')).toBeLessThan(html.indexOf('rel="stylesheet"'))

  await page.goto('/')
  const preloads = () =>
    page.locator('link[rel="preload"][as="image"], link[rel="modulepreload"]').evaluateAll((links) =>
      links.map((link) => `${link.getAttribute('rel') ?? ''} ${link.getAttribute('href') ?? link.getAttribute('imagesrcset') ?? ''}`),
    )
  const onLanding = await preloads()
  expect(onLanding.some((link) => link.startsWith('modulepreload /assets/LandingPage-'))).toBe(true)
  expect(onLanding.filter((link) => link.startsWith('preload ') && link.includes('hero-fish-'))).toHaveLength(1)
  expect(onLanding.filter((link) => link.startsWith('preload ') && link.includes('hero-conduits-'))).toHaveLength(2)

  // A first visit to another route downloads neither the landing code nor its pictures.
  const other = await page.context().newPage()
  await mockApi(other)
  const fetched: string[] = []
  other.on('request', (request) => fetched.push(request.url()))
  await other.goto('/privacy')
  await expect(other.getByRole('heading', { level: 1 })).toBeVisible()
  await other.waitForLoadState('load')
  const otherPreloads = await other
    .locator('link[rel="preload"][as="image"], link[rel="modulepreload"]')
    .evaluateAll((links) => links.map((link) => link.getAttribute('href') ?? link.getAttribute('imagesrcset') ?? ''))
  expect(otherPreloads.filter((link) => link.includes('LandingPage-') || link.includes('hero-'))).toEqual([])
  expect(fetched.filter((url) => /LandingPage-|BelowTheFold-|hero-(fish|conduits)-/.test(url))).toEqual([])
})

test('the first screen\'s largest paint is fetched at high priority', async ({ page }, info) => {
  const phone = info.project.name.startsWith('phone')
  const cdp = await page.context().newCDPSession(page)
  await cdp.send('Network.enable')
  const requests: { url: string; priority: string; at: number }[] = []
  cdp.on('Network.requestWillBeSent', (event) => {
    requests.push({ url: event.request.url, priority: event.request.initialPriority, at: event.timestamp })
  })
  await page.addInitScript(() => {
    const paints: string[] = []
    Object.assign(window, { __lcp: paints })
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries() as (PerformanceEntry & { url: string })[]) paints.push(entry.url)
    }).observe({ type: 'largest-contentful-paint', buffered: true })
  })
  await page.goto('/', { waitUntil: 'load' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await page.waitForTimeout(500)
  const priority = (stem: string) => requests.find((request) => request.url.includes(`/${stem}-`))?.priority
  // The fish is the brand mark everywhere; below lg the conduits are the largest paint, so they are high there only.
  expect(priority('hero-fish')).toBe('High')
  expect(priority('hero-conduits')).toBe(phone ? 'High' : 'Low')
  if (phone) {
    const largest = await page.evaluate(() => (window as unknown as { __lcp: string[] }).__lcp.at(-1) ?? '')
    expect(largest).toContain('/hero-conduits-')
  }
})

test('with accounts configured, the public page paints without waiting for the auth code', async ({ page }) => {
  // The auth code (Amplify) is held back: the hero must still render, and the session is read once it arrives.
  let release: () => void = () => undefined
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  let asked = false
  await page.route(/\/assets\/amplify-[\w-]+\.js$/, async (route) => {
    asked = true
    await held
    await route.fallback()
  })
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect.poll(() => asked).toBe(true)
  release()
  await expect(page.getByRole('region', { name: 'Phishing or legitimate?' })).toBeVisible()
})

test('the hero pictures are fetched at the size they render at', async ({ page }) => {
  await page.goto('/')
  await fishLoaded(page)
  for (const selector of ['[data-art="hero-fish"] img', '[data-art="hero-conduits"] img:visible']) {
    const images = hero(page).locator(selector)
    for (const image of await images.all()) {
      const { hinted, rendered } = await image.evaluate((element: HTMLImageElement) => {
        // The browser's reading of the hint: entries split at top level commas (clamp() has its
        // own), the first whose media condition matches, its length resolved by a probe.
        const entries: string[] = []
        let depth = 0
        let start = 0
        for (let index = 0; index < element.sizes.length; index++) {
          const char = element.sizes[index]
          if (char === '(') depth++
          else if (char === ')') depth--
          else if (char === ',' && depth === 0) {
            entries.push(element.sizes.slice(start, index).trim())
            start = index + 1
          }
        }
        entries.push(element.sizes.slice(start).trim())
        const parsed = entries.map((entry) => {
          const match = /^(\([^()]*\)(?:\s+and\s+\([^()]*\))*)\s+(.+)$/.exec(entry)
          return match ? { media: match[1] ?? '', length: match[2] ?? '' } : { media: '', length: entry }
        })
        const chosen = parsed.find(({ media }) => media === '' || matchMedia(media).matches)
        if (!chosen) throw new Error(`No entry of "${element.sizes}" applies.`)
        const length = chosen.length
        const probe = document.createElement('div')
        probe.style.cssText = `position:absolute;visibility:hidden;width:${length}`
        document.body.append(probe)
        const width = probe.getBoundingClientRect().width
        probe.remove()
        // The laid out width, which the fish's entrance scale and float do not change.
        return { hinted: width, rendered: Number.parseFloat(getComputedStyle(element).width) }
      })
      // Never smaller (the picture would be soft), and at most a classic scrollbar wider.
      expect(hinted).toBeGreaterThanOrEqual(rendered - 0.5)
      expect(hinted - rendered).toBeLessThanOrEqual(16)
    }
  }
  // The conduits are one file: every copy that shows loads it once.
  const conduits = await hero(page)
    .locator('[data-art="hero-conduits"] img:visible')
    .evaluateAll((images: HTMLImageElement[]) => images.map((image) => image.currentSrc))
  expect(conduits.length).toBeGreaterThan(0)
  expect(new Set(conduits).size).toBe(1)
})

/**
 * Every animation and transition running under an element: when nothing may
 * move, there must be none at all, not even a fade into place.
 */
function movingIn(element: Element): number {
  return element.getAnimations({ subtree: true }).filter((animation) => animation.playState === 'running').length
}

/** The same, for the whole page. */
function movingOnPage(): number {
  return document.getAnimations().filter((animation) => animation.playState === 'running').length
}

/** The play state of every looping animation in a section, CSS and scripted alike. */
async function loopStates(section: Locator): Promise<string[]> {
  return section.evaluate((element) =>
    element
      .getAnimations({ subtree: true })
      .filter((animation) => animation.effect?.getTiming().iterations === Number.POSITIVE_INFINITY)
      .map((animation) => animation.playState),
  )
}

/** Where a packet of light is right now: its transform, sampled twice. */
async function packetMoves(page: Page): Promise<boolean> {
  const packet = hero(page).locator('.hero-packet:visible').first()
  const first = await packet.evaluate((element) => getComputedStyle(element).transform)
  await page.waitForTimeout(400)
  const second = await packet.evaluate((element) => getComputedStyle(element).transform)
  return first !== second
}

test('the light keeps travelling the conduits while the hero is on screen', async ({ page }) => {
  await page.goto('/')
  await fishLoaded(page)
  const stage = hero(page)
  await expect(stage).toHaveAttribute('data-motion', 'running')
  // Not just an entrance: well after load, light is still moving along the tubes.
  await page.waitForTimeout(2500)
  const states = await loopStates(stage)
  expect(states.length).toBeGreaterThan(8)
  expect(new Set(states)).toEqual(new Set(['running']))
  expect(await packetMoves(page)).toBe(true)
  // Several packets are in flight at once.
  const lit = await stage
    .locator('.hero-packet:visible')
    .evaluateAll((packets) => packets.filter((element) => Number(getComputedStyle(element).opacity) > 0.3).length)
  expect(lit).toBeGreaterThanOrEqual(2)
  // No control floats over the hero.
  await expect(stage.getByRole('button')).toHaveCount(0)
})

test('the footer control stops every animation on the page, with the mouse or the keyboard, and remembers it', async ({ page }) => {
  await page.goto('/')
  await fishLoaded(page)
  const stage = hero(page)
  const pause = page.getByRole('contentinfo').getByRole('button', { name: 'Pause animations' })
  await pause.scrollIntoViewIfNeeded()
  await pause.click()
  await expect(stage).toHaveAttribute('data-motion', 'still')
  await expect(page.locator('html')).toHaveAttribute('data-motion', 'still')
  // The site's one announcement of the setting, whichever control changed it (MotionProvider).
  const said = page.getByRole('status').filter({ hasText: /^Animations (paused|playing)\.$/ })
  await expect(said).toHaveText('Animations paused.')
  // Every section is still: no loop, scripted or CSS, anywhere on the page.
  await expect.poll(() => page.evaluate(movingOnPage)).toBe(0)
  for (const section of ['How it works', 'What PhishAI teaches', 'One message in. Its red flags out.']) {
    await expect(page.getByRole('region', { name: section })).toHaveAttribute('data-motion', 'still')
  }

  const play = page.getByRole('contentinfo').getByRole('button', { name: 'Play animations' })
  await play.focus()
  await page.keyboard.press('Enter')
  await expect(stage).toHaveAttribute('data-motion', /running|paused/)
  await expect(said).toHaveText('Animations playing.')

  // The choice survives a reload, entrance included: nothing rises or fades in.
  await page.getByRole('contentinfo').getByRole('button', { name: 'Pause animations' }).press('Space')
  await page.reload()
  await expect(hero(page)).toHaveAttribute('data-motion', 'still')
  expect(await hero(page).evaluate(movingIn)).toBe(0)
  await expect(hero(page).locator('.hero-enter').first()).toHaveCSS('opacity', '1')
})

test('a keyboard user reaches the animation control on the second Tab, beside the skip link, and nothing shows until then', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name.startsWith('phone'), 'A keyboard path.')
  await page.goto('/')
  await fishLoaded(page)
  const early = page.getByRole('button', { name: 'Pause animations' }).first()
  // Hidden from sight (clipped away, not from assistive technology) until focused: no button in the hero.
  const clipped = (element: Element) => {
    const style = getComputedStyle(element)
    return style.position === 'absolute' && style.clipPath !== 'none'
  }
  expect(await early.evaluate(clipped)).toBe(true)
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(early).toBeFocused()
  expect(await early.evaluate(clipped)).toBe(false)
  const box = await early.boundingBox()
  expect(box && box.width > 100 && box.y < 80).toBe(true)
  await page.keyboard.press('Enter')
  await expect(page.locator('html')).toHaveAttribute('data-motion', 'still')
  await expect(page.getByRole('button', { name: 'Play animations' }).first()).toBeFocused()
  // The footer's control says the same.
  await expect(page.getByRole('contentinfo').getByRole('button', { name: 'Play animations' })).toBeAttached()
})

test('paused, nothing moves anywhere: no hover lift, no reveal, no tagline fade, and no scroll work', async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.setItem('phishai-motion', 'paused')
  })
  await page.goto('/')
  // Scroll through the page: reveals and the tagline show their final state at once.
  await page.evaluate(async () => {
    for (let y = 0; y < document.documentElement.scrollHeight; y += 300) {
      window.scrollTo({ top: y, behavior: 'instant' })
      await new Promise((resolve) => setTimeout(resolve, 40))
      if (document.getAnimations().some((animation) => animation.playState === 'running')) throw new Error(`Something moved at ${String(y)}px.`)
    }
  })
  const words = trace(page).locator('.tagline-word')
  await expect(words.first()).toHaveAttribute('data-active', 'true')
  expect(await words.evaluateAll((elements) => elements.every((element) => getComputedStyle(element).opacity === '1'))).toBe(true)
  // Hovering a card does not lift it.
  const card = page.getByRole('region', { name: 'Key features' }).locator('.benefit-card').first()
  await card.scrollIntoViewIfNeeded()
  await card.hover()
  await page.waitForTimeout(150)
  await expect(card).toHaveCSS('transform', 'none')
  expect(await page.evaluate(movingOnPage)).toBe(0)
})

test('the hero holds its motion once it is scrolled away, and picks it up again', async ({ page }) => {
  await page.goto('/')
  await fishLoaded(page)
  await expect(hero(page)).toHaveAttribute('data-motion', 'running')
  await page.getByRole('region', { name: 'Questions, answered' }).scrollIntoViewIfNeeded()
  await expect(hero(page)).toHaveAttribute('data-motion', 'paused')
  expect(new Set(await loopStates(hero(page)))).toEqual(new Set(['paused']))
  await page.evaluate(() => {
    window.scrollTo({ top: 0, behavior: 'instant' })
  })
  await expect(hero(page)).toHaveAttribute('data-motion', 'running')
})

test('nothing moves under reduced motion: everything simply appears', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  await fishLoaded(page)
  await expect(hero(page)).toHaveAttribute('data-motion', 'still')
  // Nothing loops, so the footer offers nothing to pause.
  await expect(page.getByRole('contentinfo').getByRole('button', { name: /animations/ })).toHaveCount(0)
  await page.waitForTimeout(400)
  expect(await page.evaluate(movingOnPage)).toBe(0)
  const transformed = await hero(page).evaluate((element) =>
    [...element.querySelectorAll('.hero-float, .hero-enter-fish, .hero-enter-rise, .hero-enter, .hero-conduit-drift')].filter(
      (node) => getComputedStyle(node).transform !== 'none',
    ).length,
  )
  expect(transformed).toBe(0)
  await expect(hero(page).locator('.hero-packet').first()).toHaveCSS('opacity', '0')
  // Down the page too: every reveal is simply there, with no fade or rise, while scrolling and after.
  for (let y = 0; y < 6000; y += 500) {
    await page.evaluate((top) => {
      window.scrollTo(0, top)
    }, y)
    await page.waitForTimeout(60)
    expect(await page.evaluate(movingOnPage)).toBe(0)
  }
  const reveals = await page.locator('.reveal').evaluateAll((nodes) =>
    nodes.map((node) => {
      const style = getComputedStyle(node)
      return `${style.transitionDuration} ${style.opacity} ${style.transform}`
    }),
  )
  expect(reveals.length).toBeGreaterThan(4)
  expect(new Set(reveals)).toEqual(new Set(['0s 1 none']))
})

const trace = (page: Page) => page.getByRole('region', { name: 'What PhishAI teaches' })

/** The hook's vertical offset in the envelope scene, from its computed transform. */
async function hookOffset(page: Page): Promise<number> {
  return trace(page)
    .locator('.trace-hook')
    .evaluate((element) => {
      const transform = getComputedStyle(element).transform
      return transform === 'none' ? 0 : new DOMMatrixReadOnly(transform).m42
    })
}

/** Scrolls so the scene's top is `share` of the way down the viewport. */
async function scrollScene(page: Page, share: number) {
  await trace(page)
    .locator('.trace-scene')
    .evaluate((element, at) => {
      const top = element.getBoundingClientRect().top + window.scrollY
      window.scrollTo({ top: top - window.innerHeight * at, behavior: 'instant' })
    }, share)
  await page.waitForTimeout(250)
}

test('the hook comes all the way down to the seal as the page scrolls, catches it, and tugs the envelope up', async ({ page }) => {
  await page.goto('/')
  await scrollScene(page, 1.05)
  const before = await hookOffset(page)
  await scrollScene(page, 0.75)
  const during = await hookOffset(page)
  await scrollScene(page, 0.15)
  const after = await hookOffset(page)
  // Up out of the scene, then lower, then at rest on the seal.
  expect(before).toBeLessThan(during)
  expect(during).toBeLessThan(after)
  expect(after).toBeCloseTo(0, 0)
  await expect(trace(page).locator('.trace-ring')).toHaveCSS('opacity', '1')
  // The envelope has been tugged up and the seal has closed over the point.
  await expect(trace(page).locator('.trace-envelope').first()).toHaveCSS('transform', /^(?:none|matrix\(1, 0, 0, 1, 0, 0\))$/)
  await expect(trace(page).locator('.trace-bite')).toHaveCSS('opacity', '1')
  // At rest the hook has reached the seal at the envelope's middle: its bend hangs below the seal's centre, and the seal sits within the hook.
  const [hook, seal, envelope] = await Promise.all([
    trace(page).locator('.trace-hook-metal').boundingBox(),
    trace(page).locator('.ta-seal-edge').first().boundingBox(),
    trace(page).locator('.ta-edge').boundingBox(),
  ])
  if (!hook || !seal || !envelope) throw new Error('The scene is not drawn.')
  const sealCentre = { x: seal.x + seal.width / 2, y: seal.y + seal.height / 2 }
  expect(hook.y + hook.height).toBeGreaterThan(sealCentre.y + seal.height / 2)
  expect(hook.x).toBeLessThan(sealCentre.x)
  expect(hook.x + hook.width).toBeGreaterThan(sealCentre.x)
  expect(Math.abs(sealCentre.x - (envelope.x + envelope.width / 2))).toBeLessThan(2)
  // And it has presence: at least a tenth of the envelope's width.
  expect(hook.width).toBeGreaterThan(envelope.width / 10)
  // The line stays on the hook: it ends at the hook's eye.
  const [line, eye] = await Promise.all([trace(page).locator('.trace-line').boundingBox(), trace(page).locator('.ta-hook-eye').boundingBox()])
  if (!line || !eye) throw new Error('The line is not drawn.')
  expect(Math.abs(line.y + line.height - eye.y)).toBeLessThan(4)
  await expectNoHorizontalOverflow(page)
})

test('the line stays taut and on the hook all the way down', async ({ page }) => {
  await page.goto('/')
  for (const share of [1.05, 0.9, 0.75, 0.6, 0.45, 0.3, 0.15]) {
    await scrollScene(page, share)
    const [line, eye] = await Promise.all([trace(page).locator('.trace-line').boundingBox(), trace(page).locator('.ta-hook-eye').boundingBox()])
    if (!line || !eye) continue
    // Clipped at the top of the picture, the line still reaches down to the eye wherever the hook is.
    expect(Math.abs(line.y + line.height - eye.y), String(share)).toBeLessThan(6)
  }
})

test('the envelope scene shows its composed state, still, under reduced motion and when paused', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  await scrollScene(page, 1.05)
  expect(await hookOffset(page)).toBe(0)
  await expect(trace(page).locator('.trace-ring')).toHaveCSS('opacity', '1')

  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await page.goto('/')
  await page.getByRole('contentinfo').getByRole('button', { name: 'Pause animations' }).click()
  await scrollScene(page, 1.05)
  expect(await hookOffset(page)).toBe(0)
  await expect(trace(page)).toHaveAttribute('data-motion', 'still')
})

for (const width of [1280, 768]) {
  test(`the three steps line up side by side at ${String(width)} wide: one height of preview, one line of headings and of paragraphs`, async ({ page }, testInfo) => {
    test.skip(!testInfo.project.name.startsWith('desktop'), 'Side by side is a desktop and tablet layout.')
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/')
    const steps = page.getByRole('region', { name: 'How it works' })
    await steps.evaluate((element) => {
      element.scrollIntoView({ block: 'center', behavior: 'instant' })
    })
    await page.waitForTimeout(900)
    const tops = (selector: string) => steps.locator(selector).evaluateAll((nodes) => nodes.map((node) => node.getBoundingClientRect().top))
    const heights = await steps.locator('.step-preview').evaluateAll((nodes) => nodes.map((node) => node.getBoundingClientRect().height))
    for (const [name, values] of [
      ['headings', await tops('.step-title')],
      ['paragraphs', await tops('.step-body')],
      ['previews', await tops('.step-preview')],
      ['preview heights', heights],
    ] as const) {
      expect(values, name).toHaveLength(3)
      expect(Math.max(...values) - Math.min(...values), name).toBeLessThanOrEqual(1)
    }
    // Nothing decorative is drawn over the steps.
    await expect(steps.locator('.constellation')).toHaveCount(0)
    await expect(steps.locator('sup')).toHaveCount(0)
    // One accent, in the hero's colours: no wash behind the steps, and no orange (#e3895f) anywhere in the band.
    const paint = await steps.evaluate((element) =>
      [element, ...element.querySelectorAll('*')].map((node) => {
        const style = getComputedStyle(node)
        return `${style.backgroundImage} ${style.backgroundColor} ${style.boxShadow}`
      }),
    )
    expect(paint.filter((value) => value.includes('227, 137, 95'))).toEqual([])
    expect(paint.filter((value) => value.includes('conic-gradient'))).toEqual([])
  })
}

test('nothing in the lit sections is cut off at the edge of the screen', async ({ page }) => {
  // A section clips what spills out of it, so a scroll width check alone would not see text
  // cut off at its edge: every visible piece of text must end inside the screen.
  await page.goto('/')
  for (const name of ['Key features', 'How it works', 'What PhishAI teaches', 'One message in. Its red flags out.', 'Ready to test your instincts?']) {
    const section = page.getByRole('region', { name })
    await section.scrollIntoViewIfNeeded()
    const cut = await section.evaluate((element) => {
      const width = document.documentElement.clientWidth
      return [...element.querySelectorAll('h2, h3, p, li, mark, span')]
        .filter((node) => node.childNodes.length > 0 && [...node.childNodes].some((child) => child.nodeType === Node.TEXT_NODE && child.textContent?.trim()))
        .filter((node) => !node.closest('[aria-hidden="true"]') || node.closest('.step-number, .prism-message, [class*="Mini"]'))
        .map((node) => ({ text: node.textContent.trim().slice(0, 40), right: node.getBoundingClientRect().right, left: node.getBoundingClientRect().left }))
        .filter(({ right, left }) => right > width + 1 || left < -1)
    })
    expect(cut, name).toEqual([])
  }
})

test('the prism sends one ray to each red flag, light travels them, and the labels read large', async ({ page }) => {
  await page.goto('/')
  const section = page.getByRole('region', { name: 'One message in. Its red flags out.' })
  const panel = section.locator('.prism-panel')
  await panel.evaluate((element) => {
    element.scrollIntoView({ block: 'center', behavior: 'instant' })
  })
  // The rays are measured and drawn once the panel nears the viewport.
  await expect(panel.locator('.prism-ray')).toHaveCount(4)
  const flags = section.getByRole('list', { name: 'Its red flags' }).getByRole('listitem')
  await expect(flags).toHaveCount(4)
  // Labels at Title 2 (18px), examples never under 16px.
  for (const flag of await flags.all()) {
    await expect(flag.locator('.title-2')).toHaveCSS('font-size', '18px')
    await expect(flag.locator('.body-3')).toHaveCSS('font-size', '16px')
  }
  // Each ray ends where its label's mark is.
  const misses = await panel.evaluate((element) => {
    const origin = element.getBoundingClientRect()
    const rays = [...element.querySelectorAll('.prism-ray')]
    const marks = [...element.querySelectorAll('.prism-flag-mark')]
    return rays.map((ray, index) => {
      const path = ray as SVGPathElement
      const end = path.getPointAtLength(path.getTotalLength())
      const mark = marks[index]?.getBoundingClientRect()
      if (!mark) return Infinity
      // Side by side and stacked alike, every ray ends at its own label's mark.
      return Math.hypot(end.x - (mark.left - origin.left - 4), end.y - (mark.top - origin.top + mark.height / 2))
    })
  })
  for (const miss of misses) expect(miss).toBeLessThan(2)
  // Light is travelling the beam and rays, in a loop.
  await page.waitForTimeout(500)
  const loops = await loopStates(section)
  expect(loops.length).toBeGreaterThan(8)
  expect(new Set(loops)).toEqual(new Set(['running']))
  await expectNoHorizontalOverflow(page)
})

/** Relative luminance (WCAG 2.x) of an sRGB colour. */
function luminance([r, g, b]: readonly number[]): number {
  const channel = (value = 0) => {
    const c = value / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
}

function contrast(a: readonly number[], b: readonly number[]): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return ((light ?? 0) + 0.05) / ((dark ?? 0) + 0.05)
}

/**
 * The worst contrast between a text and the ground actually painted under it:
 * the text is made invisible, its content box (inside any padding, where the
 * glyphs are) is captured, and every pixel is compared with the text colour at
 * that point. `colours` is one colour, or for gradient text its start and end:
 * the hero heading runs left to right across its box (design rules B5).
 */
async function worstContrast(page: Page, text: Locator, colours: readonly (readonly number[])[]): Promise<number> {
  await text.scrollIntoViewIfNeeded()
  // Resolved once: hidden text no longer matches a role or text locator.
  const element = await text.elementHandle()
  const inset = await element.evaluate((node: HTMLElement) => {
    node.style.setProperty('color', 'transparent', 'important')
    node.style.setProperty('background-image', 'none', 'important')
    for (const child of node.querySelectorAll<HTMLElement>('*')) child.style.setProperty('visibility', 'hidden', 'important')
    const style = getComputedStyle(node)
    const side = (name: string) => Number.parseFloat(style.getPropertyValue(`padding-${name}`)) + Number.parseFloat(style.getPropertyValue(`border-${name}-width`))
    return { top: side('top'), right: side('right'), bottom: side('bottom'), left: side('left') }
  })
  const outer = await element.boundingBox()
  if (!outer) throw new Error('The text has no box.')
  const box = {
    x: outer.x + inset.left,
    y: outer.y + inset.top,
    width: outer.width - inset.left - inset.right,
    height: outer.height - inset.top - inset.bottom,
  }
  const shot = await page.screenshot({ clip: box, animations: 'disabled' })
  await element.evaluate((node: HTMLElement) => {
    node.style.removeProperty('color')
    node.style.removeProperty('background-image')
    for (const child of node.querySelectorAll<HTMLElement>('*')) child.style.removeProperty('visibility')
  })
  await element.dispose()
  // Decoded in a blank page, outside the site and its policy: each column's distinct colours.
  const decoder = await page.context().newPage()
  const columns = await decoder.evaluate(async (data) => {
    const image = new Image()
    image.src = `data:image/png;base64,${data}`
    await image.decode()
    const canvas = new OffscreenCanvas(image.width, image.height)
    const context = canvas.getContext('2d')
    if (!context) throw new Error('No canvas.')
    context.drawImage(image, 0, 0)
    const { data: rgba } = context.getImageData(0, 0, image.width, image.height)
    return Array.from({ length: image.width }, (_, x) => {
      const unique = new Set<number>()
      for (let y = 0; y < image.height; y++) {
        const at = (y * image.width + x) * 4
        unique.add(((rgba[at] ?? 0) << 16) | ((rgba[at + 1] ?? 0) << 8) | (rgba[at + 2] ?? 0))
      }
      return [...unique].map((value) => [(value >> 16) & 255, (value >> 8) & 255, value & 255])
    })
  }, shot.toString('base64'))
  await decoder.close()
  const [from = [0, 0, 0], to = from] = colours
  const name = await text.textContent()
  // The text box of the heading is the gradient's box; the content box starts at its left edge.
  const worst = Math.min(
    ...columns.flatMap((pixels, x) => {
      const t = columns.length > 1 ? x / (columns.length - 1) : 0
      const colour = from.map((channel, index) => channel + ((to[index] ?? channel) - channel) * t)
      return pixels.map((pixel) => contrast(pixel, colour))
    }),
  )
  // Recorded in the report, so the measured ratios can be read without rerunning.
  test.info().annotations.push({ type: 'contrast', description: `${(name ?? '').trim().slice(0, 32)}: ${worst.toFixed(2)}` })
  return worst
}

async function colourOf(text: Locator, property: 'color' | '--hero-from' | '--hero-to' = 'color'): Promise<number[]> {
  const value = await text.evaluate((element, name) => {
    const probe = document.createElement('span')
    probe.style.color = name === 'color' ? getComputedStyle(element).color : getComputedStyle(element).getPropertyValue(name)
    element.append(probe)
    const resolved = getComputedStyle(probe).color
    probe.remove()
    return resolved
  }, property)
  const channels = value.match(/[\d.]+/g)?.map(Number) ?? []
  return channels.slice(0, 3)
}

test('the text on the light keeps WCAG AA contrast against what is painted under it', async ({ page }) => {
  await page.goto('/')
  await fishLoaded(page)
  // Wait for the entrance to finish; the loops are measured at their brightest (animations disabled).
  await page.waitForTimeout(1600)
  const stage = hero(page)
  const heading = stage.getByRole('heading', { level: 1 })
  const headingColours = [await colourOf(heading, '--hero-from'), await colourOf(heading, '--hero-to')]
  // Large text: 3:1. Running text: 4.5:1.
  expect(await worstContrast(page, heading, headingColours)).toBeGreaterThanOrEqual(3)
  const subheading = stage.getByText('Practice on realistic emails', { exact: false })
  expect(await worstContrast(page, subheading, [await colourOf(subheading)])).toBeGreaterThanOrEqual(4.5)
  const reassurance = stage.getByText('Free to try. No account needed.')
  expect(await worstContrast(page, reassurance, [await colourOf(reassurance)])).toBeGreaterThanOrEqual(4.5)

  const cta = page.getByRole('region', { name: 'Ready to test your instincts?' })
  await cta.scrollIntoViewIfNeeded()
  await page.waitForTimeout(900)
  const ctaHeading = cta.getByRole('heading', { level: 2 })
  expect(await worstContrast(page, ctaHeading, [await colourOf(ctaHeading)])).toBeGreaterThanOrEqual(3)
  const body = cta.getByText('Start with the demo.', { exact: false })
  expect(await worstContrast(page, body, [await colourOf(body)])).toBeGreaterThanOrEqual(4.5)

  const flag = page.getByRole('list', { name: 'Its red flags' }).getByText('Lookalike domain')
  await flag.evaluate((element) => {
    element.scrollIntoView({ block: 'center', behavior: 'instant' })
  })
  await page.waitForTimeout(400)
  expect(await worstContrast(page, flag, [await colourOf(flag)])).toBeGreaterThanOrEqual(4.5)

  // The lit cards and the steps on the conic sweep.
  const card = page.getByRole('region', { name: 'Key features' }).getByText('Scams arrive in more than your inbox', { exact: false })
  await card.evaluate((element) => {
    element.scrollIntoView({ block: 'center', behavior: 'instant' })
  })
  await page.waitForTimeout(900)
  expect(await worstContrast(page, card, [await colourOf(card)])).toBeGreaterThanOrEqual(4.5)
  const step = page.getByRole('region', { name: 'How it works' }).getByText('Decide whether it is phishing', { exact: false })
  await step.evaluate((element) => {
    element.scrollIntoView({ block: 'center', behavior: 'instant' })
  })
  await page.waitForTimeout(900)
  expect(await worstContrast(page, step, [await colourOf(step)])).toBeGreaterThanOrEqual(4.5)
  const stepsHeading = page.getByRole('heading', { name: 'How it works' })
  expect(await worstContrast(page, stepsHeading, [await colourOf(stepsHeading)])).toBeGreaterThanOrEqual(3)
})

test('the page stays accessible with the luminous moments rendered', async ({ page }) => {
  await page.goto('/')
  await fishLoaded(page)
  // The sections below the demo are the page's second chunk: let them arrive first.
  await expect(page.getByRole('region', { name: 'Ready to test your instincts?' })).toBeAttached()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})

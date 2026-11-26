import { expect, test, type Locator, type Page } from '@playwright/test'
import type { Scenario, VoiceScenario, WebScenario } from '../src/api/types.ts'
import { emailScenario, voiceScenario, webScenario } from '../src/test/fixtures.ts'
import { expectAccessible, learner, mockApi, showDemoScenario, signIn } from './support.ts'

/*
 * The height cap that keeps the demo's answer buttons on a laptop screen belongs to the
 * demo alone. The hero's example shows the whole message, the signed in round fits it to the screen until the answer, and
 * inside the demo a long subject, sender or address never squeezes the message out.
 */

const SHORT_LAPTOPS = [
  { width: 1366, height: 657 },
  { width: 1280, height: 720 },
  { width: 1536, height: 730 },
  { width: 1280, height: 800 },
] as const

test.skip(({ isMobile }) => isMobile, 'The cap applies from tablet width; phones scroll the page.')

/*
 * Keyboard scrolling without Chromium's glide. Chromium animates an arrow, Home or End
 * scroll over a few frames and can drop the next scrolling key that arrives during that
 * animation or just after it, even on a bare page with none of the site's code, and more
 * often the busier the machine. That is the browser's animation, not the frame's
 * behaviour, so the keyboard test below drives Chromium with instant scrolling: every key
 * lands at once and each check reads exactly where that key put the frame. Nothing else in
 * this file scrolls by input. Programmatic and CSS smooth scrolling are instant as well
 * under this switch, so it stays here rather than in the shared projects, whose landing
 * tests exercise the page's smooth scrolling.
 */
test.use({ launchOptions: { args: ['--disable-smooth-scrolling'] } })

/** How the frame and its message box are sized: what overflows, and whether anything is cut. */
function frameState(article: Locator) {
  return article.evaluate((frame) => {
    const body = frame.querySelector<HTMLElement>('[data-scroll-body]')
    if (!body) throw new Error('no message box')
    const box = frame.getBoundingClientRect()
    const marks = [...frame.querySelectorAll('mark[data-flag]')].map((mark) => {
      const rect = mark.getBoundingClientRect()
      return rect.top >= box.top - 1 && rect.bottom <= box.bottom + 1
    })
    return {
      maxHeight: getComputedStyle(frame).maxHeight,
      bodyOverflows: body.scrollHeight > body.clientHeight + 1,
      frameOverflows: frame.scrollHeight > frame.clientHeight + 1,
      bodyHeight: body.clientHeight,
      marksInside: marks.every(Boolean),
      marks: marks.length,
    }
  })
}

test.describe('the hero example', () => {
  for (const size of SHORT_LAPTOPS) {
    test(`shows the whole sample email at ${String(size.width)}x${String(size.height)}`, async ({ page }) => {
      await mockApi(page)
      await page.setViewportSize(size)
      await page.goto('/')
      const hero = page.getByRole('region', { name: 'Spot phishing without learning it the hard way' })
      const article = hero.getByRole('article', { name: /^Email:/ })
      await article.scrollIntoViewIfNeeded()
      await expect(article).toBeVisible()
      const state = await frameState(article)
      expect(state.maxHeight).toBe('none')
      expect(state.bodyOverflows).toBe(false)
      expect(state.frameOverflows).toBe(false)
      expect(state.marks).toBe(3)
      expect(state.marksInside).toBe(true)
      // Nothing in the example is a scroll box, so nothing in it takes focus.
      await expect(article.locator('[tabindex]')).toHaveCount(0)
    })
  }
})

test('the round fits its frame to the screen while a message is open, and shows it whole once answered', async ({ page }) => {
  await signIn(page)
  const fake = learner({ openAnswered: 0 })
  // A long first email, in the planned item so the answer's graded copy is the same message.
  const first = fake.planned[0]?.scenario
  if (first?.type !== 'email') throw new Error('The first round item is not an email.')
  first.content.body = Array.from({ length: 12 }, () => first.content.body).join('\n\n')
  await mockApi(page, { learner: fake })
  await page.setViewportSize({ width: 1366, height: 657 })
  await page.goto('/app/round')
  await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
  const article = page.getByRole('article', { name: /^Email:/ })
  await expect(article).toBeVisible()
  const answer = page.getByRole('group', { name: 'Your answer' })

  // Unanswered: the frame is capped, the long message scrolls inside it, and the answer is on screen.
  await expect.poll(async () => (await frameState(article)).maxHeight).not.toBe('none')
  const open = await frameState(article)
  expect(open.bodyOverflows || open.frameOverflows).toBe(true)
  await expect
    .poll(async () => {
      const box = await answer.boundingBox()
      return box !== null && box.y >= 0 && box.y + box.height <= 657 && box.x >= 0 && box.x + box.width <= 1366
    })
    .toBe(true)
  await expectAccessible(page)

  // Answered: nothing is capped, so the page scrolls instead and the red flag marks are inside the frame.
  await answer.getByRole('button', { name: 'Phishing' }).click()
  await expect(page.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await expect.poll(async () => (await frameState(article)).maxHeight).toBe('none')
  const state = await frameState(article)
  expect(state.bodyOverflows).toBe(false)
  expect(state.frameOverflows).toBe(false)
  expect(state.bodyHeight).toBeGreaterThan(657)
  expect(state.marks).toBeGreaterThan(0)
  expect(state.marksInside).toBe(true)
})

/*
 * Generated style content with long bars: the subject, sender and address have no length
 * limit in the contract, and a visitor may enlarge text.
 */
const LONG = 'Final notice regarding your pending account verification and the security review of recent sign in activity on every device'
const LONG_HOST = 'account-security-verification-center-notice-department.example-support-portal.test'
const longScenarios: Scenario[] = [
  {
    ...emailScenario,
    id: 'gen-email-long',
    content: {
      ...emailScenario.content,
      subject: `${LONG}: ${LONG}`,
      fromName: `Chase Security and Fraud Prevention Customer Protection Team ${LONG}`,
      fromAddress: `no-reply-security-alerts@${LONG_HOST}`,
      linkUrl: `https://${LONG_HOST}/verify/session/${'a8f3e1c94b'.repeat(8)}?continue=${'account'.repeat(10)}`,
    },
  },
  {
    ...webScenario,
    id: 'gen-web-long',
    content: { ...webScenario.content, url: `https://${LONG_HOST}/${'payroll/session/'.repeat(12)}login`, pageTitle: `${LONG} ${LONG}` },
  } satisfies WebScenario,
  {
    ...voiceScenario,
    id: 'gen-voice-long',
    content: { ...voiceScenario.content, claimedIdentity: `${LONG} ${LONG}`, callerId: '+1 202 555 0100' },
  } satisfies VoiceScenario,
]

async function enlargeText(page: Page) {
  await page.addStyleTag({ content: 'html { font-size: 150% !important; }' })
}

for (const enlarged of [false, true]) {
  for (const scenario of longScenarios) {
    test(`demo: long ${scenario.type} bars never squeeze out the message${enlarged ? ', with enlarged text' : ''}`, async ({ page }) => {
      // A full axe scan of the demo at the end: slow on a loaded machine.
      test.slow()
      await mockApi(page)
      await page.setViewportSize({ width: 1366, height: 657 })
      const article = await showDemoScenario(page, scenario)
      if (enlarged) await enlargeText(page)
      await article.scrollIntoViewIfNeeded()
      await expect
        .poll(async () => {
          const state = await frameState(article)
          const rem = await page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).fontSize))
          return {
            capped: state.maxHeight !== 'none',
            // The message keeps at least 10rem of the frame...
            roomy: state.bodyHeight >= 10 * rem - 1,
          }
        })
        .toEqual({ capped: true, roomy: true })
      // Every part of the frame is reachable: nothing is clipped beyond what scrolling shows.
      const clipped = await article.evaluate((frame) =>
        [...frame.children].some((child) => child instanceof HTMLElement && child.scrollWidth > child.clientWidth + 1 && getComputedStyle(child).overflowX === 'hidden'),
      )
      expect(clipped).toBe(false)
      await expectAccessible(page)
    })
  }
}

test('demo: a frame taller than its cap scrolls whole by keyboard, and Tab leaves it', async ({ page }) => {
  await mockApi(page)
  await page.setViewportSize({ width: 1366, height: 657 })
  const [scenario] = longScenarios
  if (!scenario) throw new Error('no long scenario')
  const article = await showDemoScenario(page, scenario)
  await enlargeText(page)
  await article.scrollIntoViewIfNeeded()
  // The fixture really overflows: long bars, enlarged text, a short screen.
  await expect.poll(async () => (await frameState(article)).frameOverflows).toBe(true)
  await expect(article).toHaveAttribute('tabindex', '0')
  const position = () => article.evaluate((frame) => Math.round(frame.scrollTop))
  const atEnd = () => article.evaluate((frame) => frame.scrollTop + frame.clientHeight >= frame.scrollHeight - 1)
  expect(await position()).toBe(0)

  await article.focus()
  await expect(article).toBeFocused()
  await page.keyboard.press('ArrowDown')
  await expect.poll(position).toBeGreaterThan(0)
  // One step, not the whole way.
  expect(await atEnd()).toBe(false)
  await page.keyboard.press('End')
  await expect.poll(atEnd).toBe(true)
  await page.keyboard.press('Home')
  await expect.poll(position).toBe(0)

  // No trap: Tab moves on to the next control, Shift+Tab back out the other side.
  await page.keyboard.press('Tab')
  await expect(article).not.toBeFocused()
  await article.focus()
  await page.keyboard.press('Shift+Tab')
  await expect(article).not.toBeFocused()
})

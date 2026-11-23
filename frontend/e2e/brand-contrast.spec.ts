// What a visitor actually sees in a branded scenario meets WCAG AA: every piece of text in
// the simulated message (body, button label, red flag highlights and their numbers, small
// print), every logo on its ground and the badges on the call screen and the browser tab.
// scripts/brand-contrast.test.ts checks the palette for every company from its tokens;
// this measures the colours the browser computes, after the cascade, in both themes, so a
// token that resolves somewhere other than where it is used cannot pass unnoticed.
import { expect, test, type Page } from '@playwright/test'
import type { AttemptResult, Organization, Scenario } from '../src/api/types.ts'
import { ORGANIZATIONS, json, mockApi, showDemoScenario } from './support.ts'
import { E2E_API_URL } from './env.ts'

/**
 * Light brand colours (filled grounds), black ones (they vanish on a dark theme), the
 * wordmark companies, companies with their own presentation, and a dark sign in page.
 */
const SAMPLE = ['robinhood', 'dhl', 'snapchat', 'apple', 'uber', 'netflix', 'spotify', 'amazon', 'microsoft', 'linkedin', 'google', 'ebay', 'paypal']

function organization(id: string): Organization {
  const found = ORGANIZATIONS.get(id)
  if (!found) throw new Error(`${id} is not in organizations.json`)
  return found
}

type Case = { scenario: Scenario; evidence: string[] }

function email(org: Organization): Case {
  const scenario: Scenario = {
    id: `contrast-email-${org.id}`,
    type: 'email',
    difficulty: 2,
    organization: org,
    content: {
      fromName: `${org.name} account team`,
      fromAddress: `alerts@${org.id}-account-review.test`,
      subject: 'Confirm your account details',
      body: 'Hi,\n\nWe noticed a sign in from a new device. Confirm within 24 hours or your account will be locked.',
      linkText: 'Confirm my account',
      linkUrl: `https://${org.id}-account-review.test/confirm`,
    },
  }
  return { scenario, evidence: [`${org.id}-account-review.test`, 'within 24 hours or your account will be locked', 'Confirm my account'] }
}

function web(org: Organization): Case {
  const scenario: Scenario = {
    id: `contrast-web-${org.id}`,
    type: 'web',
    difficulty: 2,
    organization: org,
    content: {
      url: `https://${org.id}-signin-help.test/login`,
      pageTitle: `Sign in to ${org.name}`,
      brandName: org.name,
      formFields: ['Email', 'Password'],
      submitLabel: 'Sign in',
      notice: 'Your session expired. Sign in again within 10 minutes to keep your account.',
    },
  }
  return { scenario, evidence: [`${org.id}-signin-help.test`, 'within 10 minutes', 'Password', 'Sign in'] }
}

function voice(org: Organization): Case {
  const scenario: Scenario = {
    id: `contrast-voice-${org.id}`,
    type: 'voice',
    difficulty: 2,
    organization: org,
    content: {
      callerId: '(415) 555-0148',
      claimedIdentity: `${org.name} security team`,
      transcript: 'Hello, this is the security team. Read me the code we just sent you so I can stop the transfer.',
    },
  }
  return { scenario, evidence: ['Read me the code we just sent you'] }
}

type Reading = { what: string; ratio: number; minimum: number }

/**
 * Measures, in the page, every text and logo in the scenario against what is really
 * behind it: the nearest opaque background, with translucent layers composited on it.
 */
async function measure(page: Page): Promise<Reading[]> {
  return page.getByRole('region', { name: 'Phishing or legitimate?' }).getByRole('article').evaluate((article) => {
    type Rgba = [number, number, number, number]
    const parse = (value: string): Rgba => {
      const parts = /rgba?\(([^)]+)\)/.exec(value)?.[1]?.split(/[\s,/]+/).filter(Boolean).map(Number)
      if (!parts || parts.length < 3) throw new Error(`Unreadable colour: ${value}`)
      return [parts[0] ?? 0, parts[1] ?? 0, parts[2] ?? 0, parts[3] ?? 1]
    }
    const over = (top: Rgba, bottom: Rgba): Rgba => {
      const a = top[3]
      return [top[0] * a + bottom[0] * (1 - a), top[1] * a + bottom[1] * (1 - a), top[2] * a + bottom[2] * (1 - a), 1]
    }
    const background = (element: Element): Rgba => {
      const layers: Rgba[] = []
      for (let node: Element | null = element; node; node = node.parentElement) {
        const color = parse(getComputedStyle(node).backgroundColor)
        if (color[3] > 0) layers.push(color)
        if (color[3] >= 1) break
      }
      return layers.reduceRight<Rgba>((below, layer) => over(layer, below), [255, 255, 255, 1])
    }
    const luminance = ([r, g, b]: Rgba) => {
      const channel = (v: number) => {
        const c = v / 255
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
      }
      return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
    }
    const ratio = (a: Rgba, b: Rgba) => {
      const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x)
      return ((light ?? 0) + 0.05) / ((dark ?? 0) + 0.05)
    }
    const hidden = (element: Element) => {
      const box = element.getBoundingClientRect()
      return box.width <= 1 || box.height <= 1 || getComputedStyle(element).visibility === 'hidden'
    }
    const name = (element: Element) =>
      `${element.tagName.toLowerCase()}${element.className && typeof element.className === 'string' ? `.${element.className.split(/\s+/).slice(0, 2).join('.')}` : ''} "${element.textContent.trim().slice(0, 40)}"`

    const readings: { what: string; ratio: number; minimum: number }[] = []
    // Text: every element with text of its own, inside the article.
    for (const element of article.querySelectorAll('*')) {
      const own = [...element.childNodes].some((node) => node.nodeType === Node.TEXT_NODE && (node.textContent ?? '').trim() !== '')
      if (!own || hidden(element)) continue
      readings.push({ what: name(element), ratio: ratio(parse(getComputedStyle(element).color), background(element)), minimum: 4.5 })
    }
    // Logos: an icon is a graphic (3:1). Drawn in currentColor on the ground behind it.
    for (const logo of article.querySelectorAll('svg[data-logo]')) {
      if (hidden(logo)) continue
      readings.push({ what: `logo ${logo.getAttribute('data-logo') ?? ''}`, ratio: ratio(parse(getComputedStyle(logo).color), background(logo)), minimum: 3 })
    }
    return readings
  })
}

test.describe('branded scenarios as rendered', () => {
  test.beforeEach(() => {
    test.skip(!test.info().project.name.startsWith('desktop'), 'Colours do not depend on the width; each theme runs once.')
  })

  for (const id of SAMPLE) {
    for (const build of [email, web, voice]) {
      const { scenario, evidence } = build(organization(id))
      test(`${scenario.type} ${id}: every text and logo meets AA, red flags marked`, async ({ page }) => {
        await mockApi(page)
        const result: AttemptResult = {
          verdict: 'phishing',
          correct: true,
          answer: 'phishing',
          redFlags: evidence.map((text) => ({ category: 'suspicious_link', evidence: text })),
          explanation: 'Measured for contrast.',
        }
        await page.route(`${E2E_API_URL}/v1/demo/scenarios/${scenario.id}/attempts`, (route) => json(route, result))
        const article = await showDemoScenario(page, scenario)
        for (const logo of await article.locator('svg[data-logo]').all()) await expect(logo.locator('path')).toHaveCount(1)
        await page.getByRole('region', { name: 'Phishing or legitimate?' }).getByRole('button', { name: 'Phishing' }).click()
        await expect(article.locator('mark[data-flag]').first()).toBeVisible()
        // Every flag is marked, including those inside the brand's button.
        expect(await article.locator('mark[data-flag]').count()).toBeGreaterThanOrEqual(evidence.length)

        const readings = await measure(page)
        expect(readings.some((reading) => reading.what.startsWith('sup'))).toBe(true)
        const failing = readings.filter((reading) => reading.ratio < reading.minimum).map((reading) => `${reading.what}: ${reading.ratio.toFixed(2)}`)
        expect(failing).toEqual([])
      })
    }
  }
})

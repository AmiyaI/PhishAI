// The page the build wrote and the page the app replaces it with have the same layout: nothing moves, and the document is as tall,
// when the app takes over. A visitor reading the static page must not have the content shift under them (docs/discoverability.md).
import { expect, test, type Page, type Route } from '@playwright/test'
import { mockApi } from './support.ts'

const MAIN_BUNDLE = /\/assets\/index-[\w-]+\.js$/

/** Every public page the build prerenders in the open mode build. */
const PAGES = ['/', '/privacy', '/terms', '/sign-in', '/sign-up', '/confirm', '/forgot-password']

/** The document height, and the document position of every heading, by its order and text. */
async function layoutOf(page: Page) {
  return page.evaluate(() => ({
    height: document.documentElement.scrollHeight,
    headings: [...document.querySelectorAll('h1, h2, h3, h4')]
      .filter((element) => element.getClientRects().length > 0)
      .map((element) => {
        // Where the layout puts it, not where an entrance transform has it for now: the sum of the offsets up the tree.
        let top = 0
        for (let node: HTMLElement | null = element as HTMLElement; node; node = node.offsetParent as HTMLElement | null) top += node.offsetTop
        return { text: element.textContent.trim().slice(0, 40), top }
      }),
  }))
}

for (const reducedMotion of ['no-preference', 'reduce'] as const) {
  for (const path of PAGES) {
    test(`the app takes over ${path} without moving anything (${reducedMotion === 'reduce' ? 'reduced motion' : 'full motion'})`, async ({ page }) => {
      await mockApi(page)
      await page.emulateMedia({ reducedMotion })
      let release: () => void = () => undefined
      const released = new Promise<void>((resolve) => {
        release = resolve
      })
      await page.route(MAIN_BUNDLE, async (route: Route) => {
        await released
        await route.fallback()
      })
      await page.goto(path, { waitUntil: 'commit' })
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
      // Styled and with its fonts: what the build's page looks like once it has settled.
      await page.waitForFunction(() => [...document.querySelectorAll('link[rel=stylesheet]')].every((link) => (link as HTMLLinkElement).sheet !== null))
      await page.evaluate(() => document.fonts.ready.then(() => undefined))
      await page.waitForTimeout(500)
      const before = await layoutOf(page)
      release()
      await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
      await page.evaluate(() => document.fonts.ready.then(() => undefined))
      await page.waitForTimeout(1500)
      const after = await layoutOf(page)
      // Every heading the static page had is still there, at the same place (the app adds some of its own: the demo's scenario, once it arrives, in the room the skeleton held).
      const moved: string[] = []
      for (const heading of before.headings) {
        const now = after.headings.find((candidate) => candidate.text === heading.text)
        const shift = now ? now.top - heading.top : Number.NaN
        if (!(Math.abs(shift) <= 2)) moved.push(`"${heading.text}" ${String(heading.top)} -> ${String(now?.top)}`)
      }
      expect(moved).toEqual([])
      expect(Math.abs(after.height - before.height), `document height ${String(before.height)} -> ${String(after.height)}`).toBeLessThanOrEqual(2)
    })
  }
}
